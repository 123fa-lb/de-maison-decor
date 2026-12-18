"""Persist generated images in MongoDB and keep existing disk archives readable."""
import logging
import os
import sqlite3
import threading
import time
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote, unquote

from bson import ObjectId
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, Response, StreamingResponse
from gridfs import GridFSBucket, NoFile
from starlette.concurrency import run_in_threadpool

from backend.auth import database

router = APIRouter(prefix="/api/history", tags=["Generated Images"])
BASE = Path(os.getenv("MAISON_HISTORY_DIR", str(Path(__file__).resolve().parent / "data" / "generated_history")))
DB = BASE / "history.sqlite3"
RETENTION = timedelta(days=30)
BUCKET = "generated_images"
log = logging.getLogger(__name__)


def _utcnow():
    return datetime.now(timezone.utc)


def _store(data, sku, category, white_mode=None):
    if not data or len(data) > 30 * 1024 * 1024:
        raise ValueError("Image size is outside the archive limit")
    created = _utcnow()
    bucket = GridFSBucket(database(), bucket_name=BUCKET)
    metadata = {
        "created_at": created,
        "expires_at": created + RETENTION,
        "sku": sku[:180] or "Unassigned",
        "category": category[:60] or "Image",
    }
    if category == "white" and white_mode:
        metadata["white_mode"] = white_mode
    bucket.upload_from_stream("image.jpg", data, metadata=metadata)


def cleanup():
    db = database()
    files = db[BUCKET + ".files"]
    files.create_index("metadata.expires_at")
    bucket = GridFSBucket(db, bucket_name=BUCKET)
    for doc in files.find({"metadata.expires_at": {"$lte": _utcnow()}}, {"_id": 1}).batch_size(100):
        bucket.delete(doc["_id"])


def _cleanup_legacy():
    if not DB.is_file():
        return
    cutoff = (_utcnow() - RETENTION).isoformat()
    with closing(sqlite3.connect(str(DB), timeout=5)) as con, con:
        expired = con.execute("SELECT filename FROM images WHERE created_at < ?", (cutoff,)).fetchall()
        con.execute("DELETE FROM images WHERE created_at < ?", (cutoff,))
    for (name,) in expired:
        (BASE / Path(name).name).unlink(missing_ok=True)


def _cleanup_loop():
    while True:
        try:
            cleanup()
        except Exception as exc:
            log.warning("Image history cleanup unavailable (%s)", type(exc).__name__)
        try:
            _cleanup_legacy()
        except (OSError, sqlite3.Error) as exc:
            log.warning("Legacy image cleanup unavailable (%s)", type(exc).__name__)
        time.sleep(6 * 60 * 60)


def start_history_cleanup():
    threading.Thread(target=_cleanup_loop, daemon=True, name="maison-history-retention").start()


async def archive_generated_image(request, call_next):
    response = await call_next(request)
    routes = ("/api/studio/generate", "/api/studio/white", "/api/studio/compose-local", "/api/maison/generate",
              "/api/generate/white", "/api/white-test")
    if (request.method != "POST" or request.url.path not in routes or response.status_code != 200
            or response.headers.get("X-DeMaison-Review") == "failed"
            or not response.headers.get("content-type", "").startswith("image/jpeg")):
        return response

    body = b"".join([chunk async for chunk in response.body_iterator])
    sku = unquote(response.headers.get("X-DeMaison-SKU", "Unassigned"))
    category = response.headers.get("X-DeMaison-Category", "Image")
    headers = dict(response.headers)
    for name in ("content-length", "x-demaison-sku", "x-demaison-category"):
        headers.pop(name, None)
    try:
        await run_in_threadpool(_store, body, sku, category, response.headers.get("X-DeMaison-White-Mode"))
        headers["x-demaison-history"] = "saved"
    except Exception as exc:
        log.warning("Generated image could not be archived (%s)", type(exc).__name__)
        headers["x-demaison-history"] = "unavailable"
    return Response(content=body, status_code=200, headers=headers, media_type="image/jpeg", background=response.background)


def _legacy_list(limit):
    if not DB.is_file():
        return []
    cutoff = (_utcnow() - RETENTION).isoformat()
    with closing(sqlite3.connect(str(DB), timeout=5)) as con:
        con.row_factory = sqlite3.Row
        return [dict(row) for row in con.execute(
            "SELECT id,created_at,sku,category,size FROM images WHERE created_at>=? ORDER BY created_at DESC LIMIT ?",
            (cutoff, limit),
        )]


@router.get("/images")
def list_images(limit: int = 300):
    limit = max(1, min(limit, 500))
    files = database()[BUCKET + ".files"]
    docs = files.find({"metadata.expires_at": {"$gt": _utcnow()}}).sort("metadata.created_at", -1).limit(limit)
    images = []
    for doc in docs:
        meta = doc["metadata"]
        created = meta["created_at"]
        if created.tzinfo is None:
            created = created.replace(tzinfo=timezone.utc)
        images.append({
            "id": str(doc["_id"]), "created_at": created.isoformat(),
            "sku": meta["sku"], "category": meta["category"], "size": doc["length"], "white_mode": meta.get("white_mode"),
        })
    images.extend(_legacy_list(limit))
    images.sort(key=lambda row: row["created_at"], reverse=True)
    return {"retention_days": RETENTION.days, "images": images[:limit]}


def _legacy_image(image_id):
    if not DB.is_file() or len(image_id) != 32 or any(char not in "0123456789abcdef" for char in image_id):
        raise HTTPException(404, "Image expired or not found")
    cutoff = (_utcnow() - RETENTION).isoformat()
    with closing(sqlite3.connect(str(DB), timeout=5)) as con:
        row = con.execute(
            "SELECT filename,sku,category FROM images WHERE id=? AND created_at>=?", (image_id, cutoff),
        ).fetchone()
    if not row or not (BASE / row[0]).is_file():
        raise HTTPException(404, "Image expired or not found")
    return FileResponse(
        BASE / row[0], media_type="image/jpeg", filename=f"{row[1]}_{row[2]}_{image_id[:8]}.jpg",
        headers={"Cache-Control": "private, max-age=300"},
    )


@router.get("/images/{image_id}")
def get_image(image_id: str):
    if not ObjectId.is_valid(image_id):
        return _legacy_image(image_id)
    db = database()
    ident = ObjectId(image_id)
    doc = db[BUCKET + ".files"].find_one({"_id": ident, "metadata.expires_at": {"$gt": _utcnow()}})
    if not doc:
        raise HTTPException(404, "Image expired or not found")
    try:
        image = GridFSBucket(db, bucket_name=BUCKET).open_download_stream(ident)
    except NoFile:
        raise HTTPException(404, "Image expired or not found") from None

    def chunks():
        try:
            while block := image.readchunk():
                yield block
        finally:
            image.close()

    meta = doc["metadata"]
    filename = quote(f"{meta['sku']}_{meta['category']}_{image_id[:8]}.jpg", safe="")
    return StreamingResponse(chunks(), media_type="image/jpeg", headers={
        "Content-Length": str(doc["length"]),
        "Content-Disposition": f"inline; filename*=UTF-8''{filename}",
        "Cache-Control": "private, max-age=300",
    })
