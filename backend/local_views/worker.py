"""Self-hosted single-photo reconstruction and camera rendering using TripoSR."""
import hashlib
import hmac
import logging
import math
import os
import sys
from io import BytesIO
from threading import Lock

from fastapi import FastAPI, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.responses import Response
from PIL import Image, ImageOps
from starlette.concurrency import run_in_threadpool

from backend.local_views.prepare import ASSETS

app = FastAPI(title="De Maison Decor local White worker")
log = logging.getLogger(__name__)
CAMERAS = {1: (0, 10), 2: (45, 18), 3: (90, 10), 4: (0, 82)}
MAX_UPLOAD = 20 * 1024 * 1024


class UnusablePhoto(ValueError):
    pass


def prepare_reference(data, resize_foreground):
    from backend.services.dimension_local import CutoutUnavailable, cutout
    from backend.services.memory_guard import draft

    try:
        with Image.open(BytesIO(data)) as source:
            if source.width * source.height > 50_000_000:
                raise UnusablePhoto("Photo is too large.")
            rgba = ImageOps.exif_transpose(draft(source, 1024, always=True)).convert("RGBA")
        rgba.thumbnail((1024, 1024))
        alpha = rgba.getchannel("A")
        if alpha.getextrema()[0] == 255:
            rgba, _ = cutout(rgba.convert("RGB"))
            alpha = rgba.getchannel("A")
        alpha = alpha.point(lambda value: 0 if value < 16 else value)
        if alpha.getbbox() is None:
            raise UnusablePhoto("No product was visible.")
        rgba.putalpha(alpha)
        foreground = resize_foreground(rgba, 0.78)
        reference = Image.new("RGB", foreground.size, (128, 128, 128))
        reference.paste(foreground, mask=foreground.getchannel("A"))
        return reference
    except (OSError, CutoutUnavailable, Image.DecompressionBombError) as exc:
        raise UnusablePhoto("The photo could not be prepared.") from exc


class LocalWhiteRenderer:
    def __init__(self):
        self._lock = Lock()
        self._model = None
        self._reference = None
        self._scene = None
        self._images = {}

    def _load(self):
        if self._model is not None:
            return
        os.environ["HF_HUB_OFFLINE"] = "1"
        import torch
        from omegaconf import OmegaConf

        if not (ASSETS / "model.ckpt").is_file() or not (ASSETS / "source" / "tsr").is_dir():
            raise RuntimeError("Run python -m backend.local_views.prepare first.")
        sys.path.insert(0, str(ASSETS / "source"))
        from tsr.system import TSR

        device = os.getenv("DEMAISON_LOCAL_WHITE_DEVICE", "auto")
        if device == "auto":
            device = "cuda" if torch.cuda.is_available() else "cpu"
        if device == "cpu":
            torch.set_num_threads(max(1, min(4, os.cpu_count() or 1)))
        cfg = OmegaConf.load(ASSETS / "config.yaml")
        cfg.image_tokenizer.pretrained_model_name_or_path = str(ASSETS / "dino")
        OmegaConf.resolve(cfg)
        model = TSR(cfg)
        weights = torch.load(ASSETS / "model.ckpt", map_location="cpu", weights_only=True)
        model.load_state_dict(weights)
        del weights
        model.renderer.set_chunk_size(8192)
        self._device = device
        self._model = model.to(device).eval()

    def render(self, data, variation, reference_angle):
        import numpy as np
        import torch

        with self._lock, torch.inference_mode():
            self._load()
            from tsr.utils import get_spherical_cameras, resize_foreground

            key = hashlib.sha256(data).digest()
            if key != self._reference:
                reference = prepare_reference(data, resize_foreground)
                self._scene = self._model(reference, self._device)[0]
                self._reference = key
                self._images.clear()

            angles = (variation, reference_angle)
            if angles not in self._images:
                azimuth, elevation = CAMERAS[variation]
                azimuth -= CAMERAS.get(reference_angle, CAMERAS[1])[0]
                resolution = int(os.getenv("DEMAISON_LOCAL_WHITE_RESOLUTION", "384"))
                resolution = max(192, min(resolution, 768))
                rays_o, rays_d = get_spherical_cameras(1, elevation, 1.9, 40, resolution, resolution)
                radians = math.radians(azimuth)
                c, s = math.cos(radians), math.sin(radians)
                rotation = torch.tensor(((c, -s, 0), (s, c, 0), (0, 0, 1)), dtype=rays_o.dtype)
                origins = (rays_o[0] @ rotation.T).to(self._device)
                directions = (rays_d[0] @ rotation.T).to(self._device)
                rgb = self._model.renderer(self._model.decoder, self._scene, origins, directions)
                rgb = rgb.clamp(0, 1).cpu().numpy()
                image = Image.fromarray(np.rint(rgb * 255).astype(np.uint8), "RGB")
                output = BytesIO()
                image.save(output, format="JPEG", quality=95, subsampling=0)
                self._images[angles] = output.getvalue()
            return self._images[angles]


renderer = LocalWhiteRenderer()


@app.post("/render")
async def render_angle(
    request: Request,
    file: UploadFile = File(...),
    variation: int = Form(...),
    reference_angle: int = Form(0),
    authorization: str = Header(""),
):
    expected = os.getenv("DEMAISON_WHITE_WORKER_TOKEN", "").strip()
    client = request.client.host if request.client else ""
    authorized = hmac.compare_digest(authorization.encode(), f"Bearer {expected}".encode()) if expected else (
        client in {"127.0.0.1", "::1"} and request.url.hostname in {"127.0.0.1", "localhost", "::1"}
    )
    if not authorized:
        raise HTTPException(401, "Local renderer authorization required.")
    if variation not in CAMERAS or reference_angle not in (0, *CAMERAS):
        raise HTTPException(422, "Invalid White view.")
    data = await file.read(MAX_UPLOAD + 1)
    if not data or len(data) > MAX_UPLOAD:
        raise HTTPException(422, "Reference image is missing or exceeds 20 MB.")
    try:
        jpeg = await run_in_threadpool(renderer.render, data, variation, reference_angle)
    except UnusablePhoto as exc:
        raise HTTPException(422, str(exc)) from None
    except Exception:
        log.exception("Local White render failed")
        raise HTTPException(503, "Local White renderer is unavailable.") from None
    return Response(jpeg, media_type="image/jpeg", headers={"Cache-Control": "no-store"})
