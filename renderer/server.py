"""De Maison view renderer: a small private web service that runs on your own PC or GPU server.

The Render backend sends it the cleaned product cut-out and asks for a named camera view; it answers with a
transparent PNG of that view. It never calls Gemini or any other paid service, and it keeps no photos.

Run:  uvicorn renderer.server:app --host 0.0.0.0 --port 8090
Env:  RENDERER_TOKEN       shared secret, must match DEMAISON_VIEW_RENDERER_TOKEN on Render (required)
      RENDERER_ENGINES     engines to try in order, default "lathe" (add "hunyuan3d" and/or "sf3d")
      RENDERER_CUTOUT      "1" to offer /v1/cutout (rembg isnet-general-use) for cluttered phone photos
"""

import base64
import hashlib
import hmac
import io
import json
import os
import threading
import time
from collections import OrderedDict

import numpy as np
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse, Response
from PIL import Image

from renderer import lathe, views

app = FastAPI(title="De Maison view renderer", docs_url=None, redoc_url=None, openapi_url=None)

_lock = threading.Lock()                 # one heavy job at a time
_models = OrderedDict()                  # input hash -> (engine, model); small LRU, memory only
_MAX_MODELS = int(os.getenv("RENDERER_CACHE", "6"))
MAX_BYTES = 25 * 1024 * 1024


def _engines():
    names = [n.strip() for n in os.getenv("RENDERER_ENGINES", "lathe").split(",") if n.strip()]
    return [n for n in names if n in ("lathe", "hunyuan3d", "sf3d")] or ["lathe"]


@app.middleware("http")
async def protect_uploads(request: Request, call_next):
    if request.method == "POST" and request.url.path.rstrip("/") in {"/v1/views", "/v1/cutout"}:
        expected = os.getenv("RENDERER_TOKEN", "").strip()
        supplied = request.headers.get("Authorization", "")
        if len(expected) < 16:
            return JSONResponse({"detail": "Renderer token is not configured"}, status_code=503)
        if not hmac.compare_digest(supplied.encode(), f"Bearer {expected}".encode()):
            return JSONResponse({"detail": "Unauthorised"}, status_code=401)
        length = request.headers.get("Content-Length", "")
        if not length.isascii() or not length.isdecimal() or len(length) > 10:
            return JSONResponse({"detail": "Valid Content-Length required"}, status_code=411)
        if int(length) > MAX_BYTES + 16 * 1024:
            return JSONResponse({"detail": "Upload too large"}, status_code=413)
    return await call_next(request)


def _engine_available(name):
    if name == "lathe":
        return True
    try:
        if name == "hunyuan3d":
            from renderer.engines import hunyuan3d
            return hunyuan3d.available()
        if name == "sf3d":
            from renderer.engines import sf3d
            return sf3d.available()
    except Exception:
        return False
    return False


@app.get("/health")
def health():
    return {"ok": True, "engines": [n for n in _engines() if _engine_available(n)], "views": list(views.ORDER)}


def _read_rgba(data):
    try:
        with Image.open(io.BytesIO(data), formats=("PNG", "JPEG", "WEBP")) as im:
            if max(im.size) > 2400:
                raise HTTPException(422, "image dimensions too large")
            return im.convert("RGBA")
    except (Image.DecompressionBombError, OSError, ValueError):
        raise HTTPException(422, "unreadable image") from None


def _build(engine, rgba):
    arr = np.asarray(rgba)
    if engine == "lathe":
        model = lathe.build(arr)
        iou = lathe.self_check(model, arr)
        model.report["self_check_iou"] = round(iou, 4)
        if iou < 0.90:
            raise lathe.Declined(f"reconstruction does not match the photo (IoU {iou:.2f})")
        return model
    from renderer import mesh_views
    if engine == "hunyuan3d":
        from renderer.engines import hunyuan3d as eng
    else:
        from renderer.engines import sf3d as eng
    mesh = eng.reconstruct(rgba)
    mask = (arr[..., 3] >= 128).astype(np.uint8)
    ys, xs = np.nonzero(mask)
    mesh = mesh_views.normalise(mesh, float(ys.max() - ys.min() + 1))
    yaw, iou = mesh_views.calibrate_front(mesh, mask)
    if iou < 0.80:
        raise mesh_views.MeshDeclined(f"3D shape does not match the photo (IoU {iou:.2f})")
    return {"mesh": mesh, "front_yaw": yaw, "front_iou": iou, "rgba": arr}


def _render(engine, model, name):
    if engine == "lathe":
        return lathe.render_view(model, name)
    from renderer import mesh_views
    az, lift = views.VIEWS[name]
    img, info = mesh_views.render_mesh_view(model["mesh"], model["rgba"], az, 5.0 + lift,
                                            front_yaw=model["front_yaw"], max_unseen=0.6)
    info.update(view=name, engine=engine, front_iou=round(model["front_iou"], 3), review=True)
    return img, info


@app.post("/v1/views")
async def render_views(image: UploadFile = File(...), views_json: str = Form('["three_quarter"]')):
    data = await image.read(MAX_BYTES + 1)
    if not data or len(data) > MAX_BYTES:
        raise HTTPException(422, "image missing or too large")
    try:
        requested = json.loads(views_json)
        if not isinstance(requested, list):
            raise ValueError
        wanted = list(dict.fromkeys(v for v in requested if isinstance(v, str) and v in views.VIEWS))
    except ValueError:
        raise HTTPException(422, "views_json must be a JSON list") from None
    if not wanted:
        raise HTTPException(422, "no known view requested")
    key = hashlib.sha256(data).hexdigest()
    rgba = _read_rgba(data)
    result = {"views": {}, "declined": {}, "engine": None, "report": {}}
    started = time.time()
    import asyncio
    result = await asyncio.to_thread(_run, key, rgba, wanted, result)
    result["seconds"] = round(time.time() - started, 1)
    return result


def _run(key, rgba, wanted, result):
    with _lock:
        last_reason = "no engine available"
        for engine in _engines():
            if not _engine_available(engine):
                continue
            cache_key = (engine, key)
            try:
                if cache_key in _models:
                    model = _models.pop(cache_key)
                else:
                    model = _build(engine, rgba)
                _models[cache_key] = model
                while len(_models) > _MAX_MODELS:
                    _models.popitem(last=False)
            except Exception as exc:                       # this engine cannot handle this product
                last_reason = f"{engine}: {exc}"
                print(f"[renderer] {engine} declined: {exc}", flush=True)
                continue
            result["engine"] = engine
            result["report"] = getattr(model, "report", {}) if engine == "lathe" else {
                "front_iou": round(model["front_iou"], 3)}
            for name in wanted:
                try:
                    img, info = _render(engine, model, name)
                except Exception as exc:
                    result["declined"][name] = str(exc)[:300]
                    continue
                buf = io.BytesIO()
                Image.fromarray(img, "RGBA").save(buf, "PNG", optimize=False, compress_level=3)
                result["views"][name] = {"png_base64": base64.b64encode(buf.getvalue()).decode("ascii"),
                                         "info": info}
            if result["views"]:
                return result
            last_reason = "; ".join(f"{k}: {v}" for k, v in result["declined"].items())
        result["declined"] = {name: result["declined"].get(name, last_reason)[:300] for name in wanted}
        return result


@app.post("/v1/cutout")
async def cutout(image: UploadFile = File(...)):
    """High-quality cut-out for cluttered phone photos (keeps the heavy segmentation model off Render)."""
    if os.getenv("RENDERER_CUTOUT", "1") != "1":
        raise HTTPException(404, "cut-out disabled")
    data = await image.read(MAX_BYTES + 1)
    if not data or len(data) > MAX_BYTES:
        raise HTTPException(422, "image missing or too large")
    import asyncio
    result = await asyncio.to_thread(_cutout, _read_rgba(data).convert("RGB"))
    png = io.BytesIO()
    result.save(png, format="PNG")
    return Response(content=png.getvalue(), media_type="image/png")


_seg = None


def _cutout(image):
    global _seg
    from rembg import new_session, remove
    with _lock:
        if _seg is None:
            _seg = new_session(os.getenv("RENDERER_CUTOUT_MODEL", "isnet-general-use"))
        return remove(image, session=_seg)
