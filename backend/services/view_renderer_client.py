"""Client for the self-hosted view renderer (renderer/ in this repository, running on your own PC or GPU server).

Render never runs the heavy work itself: it sends the cleaned product cut-out over HTTPS and receives the
requested camera view as a transparent PNG. No Gemini or other paid service is involved.

Env (Render):
  DEMAISON_VIEW_RENDERER_URL      e.g. https://renderer.example.com  (empty = feature off)
  DEMAISON_VIEW_RENDERER_TOKEN    same value as RENDERER_TOKEN on the renderer (16+ characters)
  DEMAISON_VIEW_RENDERER_TIMEOUT  seconds, default 200
  DEMAISON_RENDERER_CUTOUT        "1" (default) = use the renderer's high-quality cut-out for busy backgrounds
"""

import base64
import json
import os
from io import BytesIO

from PIL import Image


class RendererUnavailable(Exception):
    """The renderer is not configured, not reachable or failed (log only, never shown to the client)."""


def configured():
    return bool(os.getenv("DEMAISON_VIEW_RENDERER_URL", "").strip()) and \
        len(os.getenv("DEMAISON_VIEW_RENDERER_TOKEN", "").strip()) >= 16


def _base():
    return os.getenv("DEMAISON_VIEW_RENDERER_URL", "").strip().rstrip("/")


def _headers():
    return {"Authorization": "Bearer " + os.getenv("DEMAISON_VIEW_RENDERER_TOKEN", "").strip()}


def _timeout():
    try:
        return max(10.0, float(os.getenv("DEMAISON_VIEW_RENDERER_TIMEOUT", "200")))
    except ValueError:
        return 200.0


def _png(rgba, limit=1600):
    image = rgba.copy()
    image.thumbnail((limit, limit), Image.Resampling.LANCZOS)
    buf = BytesIO()
    image.save(buf, "PNG", compress_level=3)
    return buf.getvalue()


def render_views(rgba, names):
    """-> (dict name -> (PIL RGBA, info), dict name -> decline reason, engine, report). Raises RendererUnavailable."""
    if not configured():
        raise RendererUnavailable("renderer not configured")
    import httpx

    files = {"image": ("product.png", _png(rgba), "image/png")}
    data = {"views_json": json.dumps(list(names))}
    try:
        with httpx.Client(timeout=_timeout()) as client:
            response = client.post(_base() + "/v1/views", files=files, data=data, headers=_headers())
    except httpx.HTTPError as exc:
        raise RendererUnavailable(f"renderer unreachable ({type(exc).__name__})") from None
    if response.status_code != 200:
        raise RendererUnavailable(f"renderer HTTP {response.status_code}")
    try:
        body = response.json()
        views = {}
        for name, item in (body.get("views") or {}).items():
            img = Image.open(BytesIO(base64.b64decode(item["png_base64"])))
            img.load()
            views[name] = (img.convert("RGBA"), item.get("info") or {})
        return views, body.get("declined") or {}, body.get("engine"), body.get("report") or {}
    except Exception as exc:
        raise RendererUnavailable(f"renderer reply unreadable ({type(exc).__name__})") from None


def cutout(image):
    """High-quality cut-out on the renderer (PIL RGB -> PIL RGBA). Raises RendererUnavailable."""
    if not configured() or os.getenv("DEMAISON_RENDERER_CUTOUT", "1").strip() != "1":
        raise RendererUnavailable("renderer cut-out off")
    import httpx

    buf = BytesIO()
    image.convert("RGB").save(buf, "JPEG", quality=95)
    try:
        with httpx.Client(timeout=min(_timeout(), 90.0)) as client:
            response = client.post(_base() + "/v1/cutout", files={"image": ("photo.jpg", buf.getvalue(), "image/jpeg")},
                                   headers=_headers())
    except httpx.HTTPError as exc:
        raise RendererUnavailable(f"renderer unreachable ({type(exc).__name__})") from None
    if response.status_code != 200:
        raise RendererUnavailable(f"renderer cut-out HTTP {response.status_code}")
    try:
        with Image.open(BytesIO(response.content)) as out:
            if out.size != image.size:
                raise RendererUnavailable("renderer cut-out dimensions do not match")
            return out.convert("RGBA")
    except (Image.DecompressionBombError, OSError, ValueError) as exc:
        raise RendererUnavailable(f"renderer cut-out unreadable ({type(exc).__name__})") from None
