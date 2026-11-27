# DEMAISON_DIMENSION_LOCAL_V4
"""
Hybrid dimension pipeline (default): the seller's own product pixels + deterministic measurement graphics.

Single product
    photo -> cut-out (local rembg; plain light backgrounds also work without rembg) -> product placed on a
    2000 px white square -> lines / arrowheads / labels placed from the product's real outline
    (dimension_render.layout_single) -> audit of the final pixels.
    Gemini is used only when no local cut-out is possible (busy background AND no rembg): ONE request that
    returns the same product on plain white, which is then cut out locally. Gemini never writes measurements.

Multi-product set
    existing free preflight (piece detection, ordering, Piece # mapping, scale checks) -> canvas of the original
    product cut-outs -> layout plan of every stroke and label (multi_item_guides.plan_annotations) -> drawn
    locally in the reference style (thin black lines, no arrowheads) -> audit + independent line detector.
    No Gemini request at all.

Disable with DEMAISON_DIMENSION_RENDERER=gemini (the V3 behaviour: Gemini draws the measurements).
"""

import gc
import os
from dataclasses import dataclass, field
from io import BytesIO

import numpy as np
from PIL import Image, ImageOps

from backend.services import dimension_render as dr

OUTPUT_SIZE = 2000


def _release():
    from backend.services import memory_guard
    memory_guard.release()


def renderer_mode():
    return os.getenv("DEMAISON_DIMENSION_RENDERER", "local").strip().lower() or "local"


def local_enabled():
    return renderer_mode() != "gemini"


class CutoutUnavailable(RuntimeError):
    """The product could not be separated from its background locally."""


@dataclass
class Result:
    content: bytes
    audit: object
    method: str
    notes: list = field(default_factory=list)
    image: object = None
    base: object = None
    layer: object = None

    @property
    def verified(self):
        return "passed" if self.audit.passed else "failed"

    def headers(self):
        h = {"X-DeMaison-Dimension-Verified": self.verified,
             "X-DeMaison-Dimension-Checks": f"{self.audit.status};local-render;{self.method}"}
        problems = list(self.audit.issues[:4]) + list(self.notes[:2])
        if problems:
            h["X-DeMaison-QA-Warnings"] = _ascii("Dimension check: " + "; ".join(problems))[:240]
        return h


def _ascii(text):
    import re
    return re.sub(r"[^\x20-\x7e]", "?", str(text))


def _jpeg(image):
    buf = BytesIO()
    image.save(buf, "JPEG", quality=95, subsampling=0)
    return buf.getvalue()


def open_image(data, limit=2400):
    with Image.open(BytesIO(data)) as src:
        if src.width * src.height > 50_000_000:
            raise ValueError("Reference image dimensions too large")
        from backend.services.memory_guard import draft
        image = ImageOps.exif_transpose(draft(src, limit)).convert("RGB")   # draft: low-memory mode only
    image.thumbnail((limit, limit), Image.Resampling.LANCZOS)
    return image


# --------------------------------------------------------------------------------------
# Cut-out
# --------------------------------------------------------------------------------------

def light_background(image, min_median=228, max_dark=0.06):
    arr = np.asarray(image.convert("RGB"), np.int16)
    border = np.concatenate([arr[:6].reshape(-1, 3), arr[-6:].reshape(-1, 3),
                             arr[:, :6].reshape(-1, 3), arr[:, -6:].reshape(-1, 3)])
    lum = border.mean(axis=1)
    return float(np.median(lum)) >= min_median and float((lum < 200).mean()) <= max_dark


def threshold_cutout(image):
    """Cut-out for products photographed on a plain light background (no model needed)."""
    import cv2
    # DEMAISON_MEMORY_V5: uint8 image + float32 per-channel distance (identical values: the median of integers is
    # an integer or a half, exact in float32) instead of full-size int16 / float64 work arrays.
    rgb = np.asarray(image.convert("RGB"))
    border = np.concatenate([rgb[:6].reshape(-1, 3), rgb[-6:].reshape(-1, 3),
                             rgb[:, :6].reshape(-1, 3), rgb[:, -6:].reshape(-1, 3)]).astype(np.int16)
    bg = np.median(border, axis=0).astype(np.float32)
    dist = np.zeros(rgb.shape[:2], np.float32)
    for c in range(3):
        np.maximum(dist, np.abs(rgb[..., c].astype(np.float32) - bg[c]), out=dist)
    alpha = np.clip((dist - 10.0) / 16.0, 0.0, 1.0)
    # Product core: clearly different from the background, closed, with enclosed holes filled (a white clock dial
    # inside a chrome ring is product, not background).
    core = (dist > 30).astype(np.uint8)
    kc = max(3, int(round(0.004 * max(core.shape))) | 1)
    core = cv2.morphologyEx(core, cv2.MORPH_CLOSE, np.ones((kc, kc), np.uint8))
    flood = core.copy()
    h, w = core.shape
    ff = np.zeros((h + 2, w + 2), np.uint8)
    for seed in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)):
        if flood[seed[1], seed[0]] == 0:
            cv2.floodFill(flood, ff, seed, 2)
    core = flood != 2                                   # everything not reachable from the border
    # Soft cast shadows (neutral, light) OUTSIDE the product core are background, not product.
    light = rgb.sum(axis=2, dtype=np.int16) > 450          # mean > 150, exactly
    sat = rgb.max(axis=2) - rgb.min(axis=2)
    shadow = (sat < 14) & light & ~core
    del light, sat
    alpha = np.where(shadow, 0.0, alpha)
    alpha = np.where(core, 1.0, alpha)
    hard = (alpha >= 0.5).astype(np.uint8)
    k = max(3, int(round(0.003 * max(hard.shape))) | 1)
    hard = cv2.morphologyEx(hard, cv2.MORPH_CLOSE, np.ones((k, k), np.uint8))
    alpha = np.maximum(alpha, hard.astype(np.float32))
    out = np.dstack([rgb, (alpha * 255).astype(np.uint8)])
    return Image.fromarray(out, "RGBA")


def cutout(image, segmenter=None):
    """-> (RGBA cut-out, method). Raises CutoutUnavailable."""
    from backend.services import multi_item_dimensions as mid
    errors = []
    try:
        rgba = (segmenter or mid.default_segmenter)(image)
        if (np.asarray(rgba.getchannel("A")) >= 128).sum() > 0.002 * image.width * image.height:
            return rgba, "segmentation"
        errors.append("segmentation found no product")
    except Exception as exc:
        errors.append(f"segmentation unavailable ({type(exc).__name__})")
    if light_background(image):
        rgba = threshold_cutout(image)
        if (np.asarray(rgba.getchannel("A")) >= 128).sum() > 0.002 * image.width * image.height:
            return rgba, "light-background"
    raise CutoutUnavailable("; ".join(errors) or "no product found")


# --------------------------------------------------------------------------------------
# Single product
# --------------------------------------------------------------------------------------

def single_spec_with_diameter(spec, diameter_text):
    out = list(spec)
    if diameter_text:
        out.append({"axis": "diameter", "text": "Ø " + diameter_text, "unit": ""})
    return out


def render_single(rgba, spec, method="segmentation", size=OUTPUT_SIZE):
    lay = dr.layout_single(rgba, spec, size)
    final = lay.layer.compose(lay.image)
    axes = {}
    for el in lay.layer.elements:
        if el.kind == "line" and el.role in ("height", "width", "diameter"):
            u = (0.0, 1.0) if el.role == "height" else (1.0, 0.0)
            lo, hi = dr.extent(lay.mask, u)
            axes[(0, el.role)] = (np.array(u), lo, hi)
    rep = dr.audit(lay.image, final, lay.layer, lay.expected, {0: lay.mask}, axes)
    return Result(_jpeg(final), rep, method, lay.notes, final, lay.image, lay.layer)


def single_dimension(image_bytes, spec, segmenter=None, size=OUTPUT_SIZE):
    image = open_image(image_bytes)
    rgba, method = cutout(image, segmenter)
    return render_single(rgba, spec, method, size)


# --------------------------------------------------------------------------------------
# Multi-product set
# --------------------------------------------------------------------------------------

# Canvas variants tried in order (free, local) until every stroke and label has clear space.
CANVAS_VARIANTS = ((None, None), (0.62, 0.20), (0.56, 0.25), (0.50, 0.30))


def grid_pieces(image, rgba, ordered, cols, gap=0.6):
    """Re-arrange the pieces (pure translation, photo order kept row by row) into a grid with generous gaps."""
    from backend.services.multi_item_canvas import _P
    img = np.asarray(image.convert("RGB"))
    alpha = np.asarray(rgba.getchannel("A"))
    union = np.zeros(alpha.shape, bool)
    for p in ordered:
        union |= p.mask
    boxes = []
    for p in ordered:
        ys, xs = np.nonzero(p.mask)
        boxes.append((int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1))
    cw = max(b[2] - b[0] for b in boxes)
    ch = max(b[3] - b[1] for b in boxes)
    g = int(gap * max(cw, ch))
    rows = (len(ordered) + cols - 1) // cols
    W, H = cols * cw + (cols + 1) * g, rows * ch + (rows + 1) * g
    out = np.full((H, W, 3), 255, np.uint8)
    out_a = np.zeros((H, W), np.uint8)
    pieces = []
    for i, (p, (x0, y0, x1, y1)) in enumerate(zip(ordered, boxes)):
        r, c = divmod(i, cols)
        ox = g + c * (cw + g) + (cw - (x1 - x0)) // 2
        oy = g + r * (ch + g) + (ch - (y1 - y0)) // 2
        own = p.mask[y0:y1, x0:x1]
        a = np.where(own, 255, np.where(union[y0:y1, x0:x1], 0, alpha[y0:y1, x0:x1])).astype(np.float32) / 255
        region = out[oy:oy + y1 - y0, ox:ox + x1 - x0]
        region[:] = (img[y0:y1, x0:x1] * a[..., None] + region * (1 - a[..., None])).astype(np.uint8)
        out_a[oy:oy + y1 - y0, ox:ox + x1 - x0] = np.maximum(out_a[oy:oy + y1 - y0, ox:ox + x1 - x0],
                                                            (a * 255).astype(np.uint8))
        m = np.zeros((H, W), bool)
        m[oy:oy + y1 - y0, ox:ox + x1 - x0] = own
        pieces.append(_P(p.number, m))
    new_img = Image.fromarray(out)
    new_rgba = new_img.convert("RGBA")
    new_rgba.putalpha(Image.fromarray(out_a))
    return new_img, new_rgba, pieces


def plan_multi(layout, items, size=OUTPUT_SIZE):
    """-> (canvas, plan). Re-builds the canvas at `size` from the preflight cut-outs, adding space if needed."""
    from backend.services import multi_item_canvas as mcanvas
    from backend.services import multi_item_guides as guides
    source = getattr(layout, "source", None)
    best = None
    for fill, gap in CANVAS_VARIANTS:
        if source is not None:
            image, rgba, ordered = source
            canvas = mcanvas.build_canvas(image, rgba, ordered, size=size, fill=fill, min_gap=gap)
        elif layout.canvas is not None and fill is None:
            canvas = layout.canvas
        else:
            break
        plan = guides.plan_annotations(canvas, items)
        if best is None or len(plan.conflicts) < len(best[1].conflicts):
            best = (canvas, plan)
        canvas = plan = None                     # DEMAISON_MEMORY_V5: a losing variant is freed immediately
        _release()
        if not best[1].conflicts:
            break
    # Many compact pieces (bowls, holders ...) in one long row leave too little room: try a 2-row grid (free).
    if best is not None and best[1].conflicts and source is not None and len(source[2]) >= 4:
        image, rgba, ordered = source
        for cols in sorted({(len(ordered) + 1) // 2, max(2, (len(ordered) + 2) // 3)}, reverse=True):
            gi, gr, gp = grid_pieces(image, rgba, ordered, cols)
            canvas = mcanvas.build_canvas(gi, gr, gp, size=size, fill=0.80, spread=False)
            plan = guides.plan_annotations(canvas, items)
            if len(plan.conflicts) < len(best[1].conflicts):
                best = (canvas, plan)
            if not plan.conflicts:
                break
    if best is None:
        raise CutoutUnavailable("the product canvas could not be prepared")
    return best


def render_multi(canvas, plan, items):
    from backend.services import multi_item_canvas as mcanvas
    size = canvas.size
    layer, expected = dr.render_plan(plan, size)
    final = layer.compose(canvas.image)
    axes = {}
    for el in layer.elements:
        if el.kind == "line" and el.role == "length" and el.piece in canvas.masks:
            u = np.asarray(el.p1, float) - np.asarray(el.p0, float)
            u = u / (np.hypot(*u) or 1.0)
            lo, hi = dr.extent(canvas.masks[el.piece], u)
            axes[(el.piece, "length")] = (u, lo, hi)
    rep = dr.audit(canvas.image, final, layer, expected, dict(canvas.masks), axes)
    notes = list(plan.conflicts[:3])
    if plan.conflicts:
        rep.issues.extend(c for c in plan.conflicts if c not in rep.issues)
        rep.status = "failed"
    content = _jpeg(final)
    _release()
    # Independent cross-check: the pixel-based line detector that judged Gemini outputs in V2/V3.
    # DEMAISON_MEMORY_V5: skipped in low-memory mode (the exact pixel audit above has already run); the large
    # work arrays of this step (~200 MB at 2000 px) do not fit a 512 MB server next to the rest of the app.
    from backend.services import memory_guard
    if not memory_guard.independent_check_enabled():
        rep.metrics["independent_detector"] = "skipped (low-memory mode)"
        return Result(content, rep, "original-cutouts", notes, final, canvas.image, layer)
    try:
        indep = mcanvas.validate_output(canvas, content, items)
        rep.metrics["independent_detector"] = indep.status
        if indep.status == "failed":
            rep.issues.extend("independent check: " + i for i in indep.issues[:3])
            rep.status = "failed"
    except Exception as exc:
        rep.metrics["independent_detector"] = f"unavailable ({type(exc).__name__})"
    return Result(content, rep, "original-cutouts", notes, final, canvas.image, layer)


def multi_dimension(layout, items, size=OUTPUT_SIZE):
    canvas, plan = plan_multi(layout, items, size)
    _release()
    return render_multi(canvas, plan, items)
