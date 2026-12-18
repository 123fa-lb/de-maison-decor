"""Render square White Background photos and detail crops from uploaded views."""

from io import BytesIO

import numpy as np
from PIL import Image, ImageFilter, ImageOps

from backend.services.photo_finish import clean_incidental_specks

CANVAS = 2000
WHITE_VIEW_LIMIT = 4


def source_view(variation, has_second):
    if variation == 2:
        return (1, "local-alternate") if has_second else (0, "local-tight")
    if variation == 3:
        return 0, "local-detail-a"
    if variation == 4:
        return int(has_second), "local-detail-b"
    return 0, "local-original"


def _mask_report(alpha):
    m = alpha >= 128
    h, w = m.shape
    area = float(m.mean())
    if not m.any():
        return {"area": 0.0, "touches_edge": False}
    ys, xs = np.nonzero(m)
    margin = max(2, int(0.004 * max(h, w)))
    touches = bool(xs.min() < margin or ys.min() < margin or xs.max() >= w - margin or ys.max() >= h - margin)
    return {"area": round(area, 4), "touches_edge": touches, "box": (int(xs.min()), int(ys.min()),
                                                                     int(xs.max()) + 1, int(ys.max()) + 1)}


def local_white(image_bytes, segmenter=None, *, mode="local-original"):
    """
    -> (JPEG bytes, report) of the uploaded photo's product on pure white, or (None, report) when the local
    cut-out is not reliable enough. Original product pixels are preserved.
    """
    from backend.services import dimension_local as dl
    report = {"mode": mode, "reliable": False}
    with Image.open(BytesIO(image_bytes)) as src:
        if src.width * src.height > 50_000_000:
            report["reason"] = "image too large"
            return None, report
        from backend.services.memory_guard import draft
        image = ImageOps.exif_transpose(draft(src, CANVAS, always=True))
        image = image.convert("RGBA" if "A" in image.getbands() or "transparency" in image.info else "RGB")
    image.thumbnail((CANVAS, CANVAS), Image.Resampling.LANCZOS)
    if image.mode == "RGBA" and image.getchannel("A").getextrema()[0] < 255:
        rgba, method = image, "uploaded-alpha"
    else:
        try:
            rgba, method = dl.cutout(image.convert("RGB"), segmenter)
        except Exception as exc:
            report["reason"] = f"cut-out unavailable ({type(exc).__name__})"
            return None, report
    report["method"] = method
    alpha = np.asarray(rgba.getchannel("A"))
    rep = _mask_report(alpha)
    report.update(rep)
    if not (0.02 <= rep["area"] <= 0.85):
        report["reason"] = f"product area {rep['area']:.0%} outside the reliable range"
        return None, report
    if rep["touches_edge"]:
        report["reason"] = "the product touches the photo edge (it may be cropped)"
        return None, report
    x0, y0, x1, y1 = rep["box"]
    pad = max(4, int(0.01 * max(image.size)))
    box = (max(0, x0 - pad), max(0, y0 - pad), min(image.width, x1 + pad), min(image.height, y1 + pad))
    cut = rgba.crop(box)
    cut, removed = clean_incidental_specks(cut, cut.getchannel("A"), minor_scratches=True)
    del rgba, alpha
    bw, bh = x1 - x0, y1 - y0
    if mode in ("local-detail-a", "local-detail-b"):
        mask = np.asarray(cut.getchannel("A")) >= 128
        ys, xs = np.nonzero(mask)
        major = xs if bw >= bh else ys
        split = (major.min() + major.max()) / 2
        selected = major <= split if mode == "local-detail-a" else major > split
        cx = int(np.median(xs[selected]))
        cy = int(np.median(ys[selected]))
        side = max(1, round(0.67 * max(bw, bh)))
        left, top = cx - side // 2, cy - side // 2
        detail = cut.crop((left, top, left + side, top + side))
        canvas = Image.new("RGB", (side, side), "white")
        canvas.paste(detail.convert("RGB"), mask=detail.getchannel("A"))
        size = min(CANVAS, max(800, side * 2))
        canvas = canvas.resize((size, size), Image.Resampling.LANCZOS)
        report.update(reliable=True, specks_cleaned=removed)
        buf = BytesIO()
        canvas.save(buf, "JPEG", quality=95, subsampling=0)
        return buf.getvalue(), report

    fill, max_upscale = (0.92, 2.0) if mode == "local-tight" else (0.80, 1.6)
    scale = min(fill * CANVAS / max(bw, bh), max_upscale)
    nw, nh = max(1, round(cut.width * scale)), max(1, round(cut.height * scale))
    cut = cut.resize((nw, nh), Image.Resampling.LANCZOS)
    canvas = Image.new("RGB", (CANVAS, CANVAS), (255, 255, 255))
    ox, oy = (CANVAS - nw) // 2, (CANVAS - nh) // 2
    # subtle soft shadow: the product silhouette, offset slightly down, blurred, very light
    a = cut.getchannel("A")
    shadow_alpha = a.filter(ImageFilter.GaussianBlur(max(6, int(0.012 * CANVAS)))).point(lambda v: int(v * 0.14))
    shadow = Image.new("RGB", (nw, nh), (60, 60, 60))
    canvas.paste(shadow, (ox, oy + max(4, int(0.006 * CANVAS))), shadow_alpha)
    canvas.paste(cut.convert("RGB"), (ox, oy), a)
    report.update(reliable=True, scale=round(scale, 3), fill=round(max(nw, nh) / CANVAS, 3), specks_cleaned=removed)
    buf = BytesIO()
    canvas.save(buf, "JPEG", quality=95, subsampling=0)
    return buf.getvalue(), report
