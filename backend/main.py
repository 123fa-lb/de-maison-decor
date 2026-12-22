import logging
import os
import threading
from io import BytesIO
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

from fastapi import FastAPI, File, Form, HTTPException, Response, UploadFile  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402
from PIL import Image, ImageOps  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402

from . import auth, gemini, local_tools as local, prompts, runs, store  # noqa: E402

app = FastAPI(title="Product Studio", docs_url=None, redoc_url=None, openapi_url=None)
MAX_BYTES = 25 * 1024 * 1024
_product_locks, _guard = {}, threading.Lock()
log = logging.getLogger("studio")

app.middleware("http")(auth.protect)
app.add_middleware(CORSMiddleware, allow_origins=auth.allowed_origins(), allow_credentials=True,
                   allow_methods=["GET", "POST", "OPTIONS"], allow_headers=["Content-Type"])
app.include_router(auth.router)


def _warm_up():
    """Connect to the database before the first sign-in, then finish runs a restart interrupted."""
    try:
        store.init()
        store.cleanup()
        runs.resume()
    except Exception as exc:  # the app still starts; sign-in reports the problem
        log.warning("Database not ready at start (%s)", type(exc).__name__)


threading.Thread(target=_warm_up, daemon=True).start()


@app.get("/api/health")
def health():
    return {"ok": True}


@app.get("/api/status")
def status():
    return {"ai_ready": gemini.demo_mode() or bool(gemini.api_key()), "demo": gemini.demo_mode(),
            "prices": gemini.IMAGE_PRICE, "batch_factor": gemini.BATCH, "input_per_m": gemini.INPUT_PER_M,
            "quality": runs.QUALITY, "redo_size": runs.REDO_SIZE, "max_refs": runs.MAX_REFS, "usd_inr": store.USD_INR,
            "keep_days": store.KEEP_DAYS, "templates": [dict(key=k, name=t["name"], structure=t["structure"], hint=t["hint"],
                                                             points=t["points"]) for k, t in prompts.TEMPLATES.items()]}


# ------------------------------------------------------------------ products

@app.post("/api/products")
def create_product(sku: str = Form("Product"), files: list[UploadFile] = File(...)):
    photos = []
    for f in files[:12]:
        data = f.file.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            raise HTTPException(413, f"{f.filename} is larger than 25 MB.")
        try:
            with Image.open(BytesIO(data)) as im:
                if im.width * im.height > 60_000_000:
                    raise HTTPException(413, f"{f.filename} has too many pixels.")
                im = ImageOps.exif_transpose(im)
                if im.mode in ("RGBA", "LA", "P"):
                    im = im.convert("RGBA")
                    flat = Image.new("RGB", im.size, "white")
                    flat.paste(im, (0, 0), im)
                    im = flat
                im = im.convert("RGB")
        except (OSError, Image.DecompressionBombError):
            raise HTTPException(422, f"{f.filename} is not a readable image.")
        im.thumbnail((1600, 1600), Image.Resampling.LANCZOS)
        out = BytesIO()  # kept small in memory: many photos can come at once
        im.save(out, "JPEG", quality=95, subsampling=0)
        photos.append(out.getvalue())
    pid, path = store.new_product(sku.strip()[:80] or "Product")
    for i, data in enumerate(photos):
        (path / f"ref{i}.jpg").write_bytes(data)
        store.keep(pid, f"ref{i}.jpg")
    return {"id": pid}


@app.post("/api/pieces")
def pieces(file: UploadFile = File(...)):
    """Counts the separate pieces in one photo, so a set is recognised on its own. No AI request, no cost."""
    data = file.file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "The photo is larger than 25 MB.")
    try:
        with Image.open(BytesIO(data)) as im:
            im = ImageOps.exif_transpose(im)
            im.draft("RGB", (1200, 1200))
            photo = im.convert("RGB")
    except (OSError, Image.DecompressionBombError):
        raise HTTPException(422, "This photo is not readable.")
    return {"pieces": min(local.one_at_a_time(local.count_pieces)(photo), 8)}


class Item(BaseModel):
    name: str = Field("", max_length=40)
    length: str = ""
    breadth: str = ""
    height: str = ""
    diameter: str = ""
    unit: Literal["cm", "mm", "in"] = "cm"


MANY = 99  # per type and SKU: not a limit for the seller, only a guard against a broken request


class Plan(BaseModel):
    white: int = Field(4, ge=0, le=MANY)
    white_mode: Literal["ai", "free"] = "ai"
    lifestyle: int = Field(2, ge=0, le=MANY)
    closeup: int = Field(2, ge=0, le=MANY)
    infographics: list[str] = Field(default_factory=list, max_length=MANY)
    dimension: int = Field(0, ge=0, le=MANY)
    scene: str = Field("auto", max_length=20)
    note: str = Field("", max_length=600)
    heading: str = Field("", max_length=70)
    points: list[str] = Field(default_factory=list, max_length=8)
    title: str = Field("", max_length=90)
    items: list[Item] = Field(default_factory=list, max_length=8)
    dim_style: Literal["angled", "upright"] = "angled"
    auto_text: bool = False  # AI writes the infographic heading / points that are left empty


class Settings(BaseModel):
    quality: Literal["economy", "balanced", "best"] = "economy"
    speed: Literal["batch", "instant"] = "batch"
    retouch: bool = True


class Order(BaseModel):
    id: str
    plan: Plan


class RunRequest(BaseModel):
    settings: Settings
    products: list[Order] = Field(min_length=1, max_length=200)


def _check(sku, plan, photos):
    for key in plan.infographics:
        t = prompts.TEMPLATES.get(key)
        if not t:
            return f"{sku}: unknown infographic type."
        low, high = t["points"]
        if plan.auto_text and not plan.points:
            continue
        if not plan.heading.strip() and not plan.auto_text:
            return f"{sku}: enter the infographic heading."
        if not low <= len(plan.points) <= high:
            return f"{sku}: {t['name']} needs {low} to {high} points; you entered {len(plan.points)}."
    if plan.white and plan.white_mode == "free" and plan.white > photos:
        return f"{sku}: free white background makes one image per photo and there are {photos} photo(s)."
    if plan.dimension and not runs.size_text([i.model_dump() for i in plan.items]):
        return f"{sku}: enter at least one measurement for the dimension image."
    return ""


@app.post("/api/runs")
def create_run(body: RunRequest):
    tasks, problems = [], []
    for order in body.products:
        path = store.product_dir(order.id)
        if not path:
            raise HTTPException(404, "A product is no longer on the server. Upload it again.")
        sku, plan = store.sku_of(path), order.plan
        plan.points = [p.strip()[:80] for p in plan.points if p.strip()]
        problem = _check(sku, plan, len(list(path.glob("ref*.jpg"))))
        if problem:
            problems.append(problem)
            continue
        data = plan.model_dump()
        tasks += runs.tasks_for(order.id, sku, data, body.settings.model_dump())
    if problems:
        raise HTTPException(422, {"message": " ".join(problems), "stop": False})
    if not tasks:
        raise HTTPException(422, {"message": "Choose at least one image.", "stop": False})
    if any(runs.is_ai(t) for t in tasks) and not (gemini.demo_mode() or gemini.api_key()):
        raise HTTPException(422, {"message": "The AI key is not set on the server. Ask the admin to add it.", "stop": True})
    return runs.summary(runs.start(tasks, body.settings.speed))


@app.get("/api/runs/{rid}")
def run_status(rid: str):
    run = runs.get(rid)
    if not run:
        raise HTTPException(404, "This run is no longer on the server.")
    return runs.summary(run)


@app.post("/api/images/{iid}/redo")
def redo(iid: str):
    row = store.image_row(iid)
    if not row:
        raise HTTPException(404, "Image not found.")
    with _guard:
        lock = _product_locks.setdefault(row["product"], threading.Lock())
    with lock:
        try:
            new, usd = runs.redo(row)
            runs.replace(row["run"], row["id"], new["id"])
            store.mark_old(row["id"])
        except local.LocalError as exc:
            raise HTTPException(422, {"message": str(exc), "stop": False})
        except gemini.AIError as exc:
            raise HTTPException(502, {"message": str(exc), "stop": exc.stop})
    return {"image": new, "usd": usd, "replaces": row["id"]}


# ------------------------------------------------------------------ results

@app.get("/api/images")
def images(limit: int = 120, skip: int = 0, q: str = ""):
    return store.recent(max(1, min(limit, 500)), max(0, skip), q[:120])


@app.get("/api/images/{iid}")
def image(iid: str, thumb: int = 0):
    data = store.image_bytes(iid, bool(thumb))
    if not data:
        raise HTTPException(404, "Image not found.")
    # An image never changes once made, so the browser keeps it: switching tabs or pages does not load it again.
    return Response(data, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=2592000, immutable"})


@app.get("/api/usage")
def usage():
    return store.usage()


class Credit(BaseModel):
    amount: float = Field(ge=0, le=10_000_000, allow_inf_nan=False)
    how: Literal["add", "set"]


@app.post("/api/credits")
def change_credits(body: Credit):
    """Only a note of the balance in the AI account; no money moves here."""
    (store.add_credits if body.how == "add" else store.set_credits)(round(body.amount, 2))
    return store.credits()


dist = ROOT / "frontend" / "dist"
if dist.is_dir():
    app.mount("/", StaticFiles(directory=dist, html=True), name="site")
