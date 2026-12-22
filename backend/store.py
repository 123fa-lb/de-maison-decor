"""Products, images, runs and the cost report, kept in MongoDB for KEEP_DAYS (30) days.
The local folder is only a working copy: the server's disk is wiped on restart, so anything missing there is
brought back from the database."""
import json
import os
import re
import shutil
import time
import uuid
from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path

from bson.binary import Binary
from PIL import Image
from pymongo import ReturnDocument

from .db import database

DATA = Path(os.getenv("DATA_DIR") or Path(__file__).resolve().parents[1] / "data")
KEEP_DAYS = int(os.getenv("KEEP_DAYS", "30"))
THUMB = 520
USD_INR = float(os.getenv("USD_INR", "90"))


def _until():
    return datetime.now(timezone.utc) + timedelta(days=KEEP_DAYS)


def _col(name):
    return database()["studio_" + name]


def init():
    """Indexes; MongoDB deletes expired documents by itself."""
    for name in ("files", "images", "runs", "products"):
        _col(name).create_index("expires_at", expireAfterSeconds=0)
    _col("images").create_index([("created", -1)])
    _col("usage").create_index([("created", -1)])


def uid(value):
    try:
        return str(uuid.UUID(str(value)))
    except ValueError:
        return None


def _put(key, data):
    _col("files").replace_one({"_id": key}, {"_id": key, "data": Binary(data), "expires_at": _until()}, upsert=True)


def _get(key):
    doc = _col("files").find_one({"_id": key})
    return bytes(doc["data"]) if doc else None


# ------------------------------------------------------------------ products

def new_product(sku):
    pid = str(uuid.uuid4())
    path = DATA / "products" / pid
    path.mkdir(parents=True)
    (path / "info.json").write_text(json.dumps({"sku": sku}), encoding="utf8")
    _col("products").insert_one({"_id": pid, "sku": sku, "created": time.time(), "expires_at": _until()})
    return pid, path


def keep(pid, name):
    """Copy a product file (photo, approved front view) to the database."""
    path = DATA / "products" / pid / name
    _put(f"p/{pid}/{name}", path.read_bytes())


def product_dir(pid):
    pid = uid(pid)
    if not pid:
        return None
    path = DATA / "products" / pid
    if (path / "info.json").exists():
        return path
    doc = _col("products").find_one({"_id": pid})
    if not doc:
        return None
    path.mkdir(parents=True, exist_ok=True)
    for f in _col("files").find({"_id": {"$regex": f"^p/{pid}/"}}):
        (path / f["_id"].rsplit("/", 1)[1]).write_bytes(bytes(f["data"]))
    (path / "info.json").write_text(json.dumps({"sku": doc["sku"]}), encoding="utf8")
    return path


def sku_of(path):
    return json.loads((path / "info.json").read_text(encoding="utf8"))["sku"]


# ------------------------------------------------------------------ images

def _jpeg(img, side, quality):
    img = img.convert("RGB")
    if max(img.size) > side:
        img = img.copy()
        img.thumbnail((side, side), Image.Resampling.LANCZOS)
    out = BytesIO()
    img.save(out, "JPEG", quality=quality, optimize=True, dpi=(300, 300))
    return out.getvalue()


def save_image(img, run, pid, sku, category, number, label="", warning="", spec=None):
    iid = str(uuid.uuid4())
    _put(f"i/{iid}", _jpeg(img, 4096, 92))
    _put(f"t/{iid}", _jpeg(img, THUMB, 82))
    row = dict(_id=iid, run=run, product=pid, sku=sku, category=category, number=number, label=label, warning=warning,
               spec=json.dumps(spec or {}), created=time.time(), expires_at=_until())
    _col("images").insert_one(row)
    return public(row)


def public(row):
    out = {k: v for k, v in row.items() if k not in ("_id", "spec", "expires_at")}
    out["id"] = row.get("_id", row.get("id"))
    return out


def image_row(iid):
    row = _col("images").find_one({"_id": uid(iid) or "-"})
    if row:
        row["id"] = row["_id"]
    return row


def mark_old(iid):
    """The image was made again. It is kept, and shown as the old version."""
    _col("images").update_one({"_id": iid}, {"$set": {"old": True}})


def images(ids):
    found = {r["_id"]: public(r) for r in _col("images").find({"_id": {"$in": list(ids)}})}
    return [found[i] for i in ids if i in found]


def recent(limit=120, skip=0, sku=""):
    """Images, newest first; sku: part of a SKU name to look for."""
    want = {"sku": {"$regex": re.escape(sku), "$options": "i"}} if sku else {}
    return [public(r) for r in _col("images").find(want).sort("created", -1).skip(skip).limit(limit)]


def image_bytes(iid, thumb=False):
    """JPEG bytes; a local copy is kept so a picture shown twice is read from the database once."""
    iid = uid(iid)
    if not iid:
        return None
    local = DATA / "cache" / f"{'t' if thumb else 'i'}-{iid}.jpg"
    if local.exists():
        return local.read_bytes()
    data = _get(f"{'t' if thumb else 'i'}/{iid}")
    if data:
        local.parent.mkdir(parents=True, exist_ok=True)
        local.write_bytes(data)
    return data


# ------------------------------------------------------------------ runs

def save_run(run):
    _col("runs").replace_one({"_id": run["id"]}, {"_id": run["id"], "status": run["status"], "run": run,
                                                  "expires_at": _until()}, upsert=True)


def load_run(rid):
    doc = _col("runs").find_one({"_id": uid(rid) or "-"})
    return doc["run"] if doc else None


def running_runs():
    return [d["run"] for d in _col("runs").find({"status": "running"})]


# ------------------------------------------------------------------ cost report

def record(sku, category, images, ok, paid, usd, batch=False):
    row = dict(created=time.time(), sku=sku, category=category, images=images, ok=int(ok), paid=paid, usd=usd, batch=int(batch))
    if usd:  # the cost comes off the credit at once, in one step, so two images finishing together both count
        cost = usd * USD_INR
        wallet = _col("credits").find_one_and_update({"_id": "main"}, {"$inc": {"left": -cost, "used": cost}},
                                                     return_document=ReturnDocument.AFTER)
        if wallet:
            row["left"] = wallet["left"]
    _col("usage").insert_one(row)


def credits():
    """The AI credit typed in by the seller, minus what images have cost since. None until it is typed in."""
    return _col("credits").find_one({"_id": "main"}, {"_id": 0})


def add_credits(amount):
    _col("credits").update_one({"_id": "main"}, {"$inc": {"left": amount, "added": amount, "used": 0}}, upsert=True)


def set_credits(amount):
    """Starts again from the balance the AI account shows now."""
    _col("credits").replace_one({"_id": "main"}, dict(_id="main", left=amount, added=amount, used=0), upsert=True)


def usage():
    rows = list(_col("usage").find({}, {"_id": 0}).sort("created", -1))
    total = dict(images=sum(r["images"] for r in rows), paid=sum(r["paid"] for r in rows),
                 usd=sum(r["usd"] for r in rows), skus=len({r["sku"] for r in rows}))
    return {"credits": credits(), "total": total, "recent": [dict(r, id=i) for i, r in enumerate(rows[:200])]}


def cleanup():
    """The database expires old records itself; this also clears the local working copy."""
    now = datetime.now(timezone.utc)
    for name in ("files", "images", "runs", "products"):
        _col(name).delete_many({"expires_at": {"$lt": now}})
    limit = time.time() - 2 * 86400
    for name in ("products", "cache"):
        folder = DATA / name
        for p in folder.iterdir() if folder.is_dir() else []:
            if p.stat().st_mtime < limit:
                shutil.rmtree(p, ignore_errors=True) if p.is_dir() else p.unlink(missing_ok=True)
