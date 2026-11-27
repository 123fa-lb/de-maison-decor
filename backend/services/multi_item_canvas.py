# DEMAISON_MULTI_DIM_CANVAS_V1
"""
Multi-item DIMENSION images: deterministic input preparation, output validation and product restore.

WHY (causes found in the pipeline, not in the prompt)
-----------------------------------------------------
1. The raw seller photo was sent to Gemini as-is (any aspect ratio, products often close to the edges,
   grey/shadowed backdrop) together with "add white canvas padding if needed". Gemini cannot add
   padding without re-drawing the whole picture, so it re-composed the scene: products moved, shrank or
   changed, measurement lines were squeezed into too little space (incomplete lines, misplaced labels)
   and stray shapes appeared in front of the products.
2. Nothing checked the RESULT except one AI transcription of the labels. Product count, product shape and
   whether each line really spans its product were never measured.

WHAT THIS MODULE DOES (all local, free, no extra Gemini request)
----------------------------------------------------------------
build_canvas()     The products are cut out with the existing segmentation (rembg pieces from preflight)
                   and placed, unchanged and in their original arrangement, on a PURE WHITE square canvas
                   with generous margins. Gemini receives this canvas, so it only has to ADD lines and
                   labels; nothing needs to move. Piece boxes and long-axis ends are known exactly on it.
validate_output()  Measures Gemini's result against the canvas:
                     * clean white background;
                     * product count (no missing products, no extra/phantom objects);
                     * per-product shape (IoU after alignment) -> product altered or not;
                     * per-product LENGTH LINE: a straight dark line parallel to that product's long axis,
                       nearest to that product, covering its full extent (coverage %) and not running far
                       past it;
                     * width line present; label text present beside the length line; marks drawn over a
                       product.
                   Critical problems make the image FAILED - it is never marked verified.
restore_products() When the result is well aligned and the products' shapes are intact, the ORIGINAL
                   product pixels are composited back over Gemini's rendering of them (lines and labels
                   are Gemini's and are not touched). This guarantees the original colour, finish and
                   details. Nothing is drawn: no line, arrow or text is ever rendered locally.

Dependencies: NumPy, OpenCV, Pillow (already required). Never raises from validate_output/restore.
"""

import math
import os
from dataclasses import dataclass, field
from io import BytesIO

import cv2
import numpy as np
from PIL import Image, ImageOps

CANVAS_SIZE = 1536
FILL = 0.68                    # longest side of the product group as a fraction of the canvas (v3: 0.64 -> 0.68; margins stay >15%)

# validation thresholds (fractions of the canvas unless stated)
BG_MIN_MEDIAN = 228
BG_MAX_DARK = 0.06
SHAPE_FAIL_IOU = 0.62
SHAPE_WARN_IOU = 0.78
LINE_OK_COVERAGE = 0.85
LINE_MIN_COVERAGE = 0.50
LINE_MAX_ANGLE_DEG = 13.0     # Gemini draws lines a few degrees off the axis; adjacent pieces are separated by gap/extent
LINE_MAX_OVERSHOOT = 0.25      # of the product length, per end
PHANTOM_MIN_FRACTION = 0.25    # an extra blob at least this share of the smallest product is an object


# --------------------------------------------------------------------------------------
# 1. Input canvas
# --------------------------------------------------------------------------------------

@dataclass
class Canvas:
    image: object                                  # PIL RGB, size x size
    alpha: np.ndarray                              # float32 0..1, product alpha
    masks: dict                                    # piece number -> bool array (size x size)
    size: int = CANVAS_SIZE
    boxes: dict = field(default_factory=dict)      # piece number -> [l, t, r, b] fractions of the canvas
    geometry: dict = field(default_factory=dict)   # same format as multi_item_gemini._piece_geometry
    spread: object = None                          # per-piece translation (px) applied by spread_pieces, or None
    plan: object = None                            # multi_item_guides.Plan when layout guides were sent to Gemini

    def jpeg(self, quality=95):
        buf = BytesIO()
        self.image.save(buf, "JPEG", quality=quality, subsampling=0)
        return buf.getvalue()


class _P:
    def __init__(self, number, mask):
        self.number, self.mask = number, mask


MIN_NEIGHBOUR_GAP = 0.15        # free space between neighbouring products (room for a line + its label), fraction of the group size


def _outline(mask, limit=500):
    contours, _ = cv2.findContours(mask.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    pts = np.vstack([c.reshape(-1, 2) for c in contours]).astype(np.float64)
    step = max(1, len(pts) // limit)
    return pts[::step]


def _min_dist(a, b):
    best = np.inf
    for chunk in range(0, len(a), 200):
        d = a[chunk:chunk + 200, None, :] - b[None, :, :]
        best = min(best, float(np.sqrt((d ** 2).sum(-1)).min()))
    return best


def spread_pieces(image, rgba, ordered, min_gap=None):
    """
    Products that nearly touch leave no room for a line and its label between them - a cause of misplaced and
    overlapping labels. When the pieces lie along one row and a neighbour is closer than `min_gap`, the pieces
    are moved apart ALONG THE ROW ONLY (pure translation: no rotation, no resizing, same order). Nothing else
    changes. -> (image, rgba, pieces, offsets_px) - the inputs unchanged when no spreading is needed.
    """
    n = len(ordered)
    min_gap = MIN_NEIGHBOUR_GAP if min_gap is None else min_gap
    if n < 2 or os.getenv("DEMAISON_MULTI_DIM_SPREAD", "1").strip() == "0":
        return image, rgba, ordered, None
    cents = np.array([np.argwhere(p.mask)[:, ::-1].mean(0) for p in ordered])
    centred = cents - cents.mean(0)
    vals, vecs = np.linalg.eigh(centred.T @ centred / n)
    if vals[1] < 2.0 * max(vals[0], 1e-9) and n > 2:
        return image, rgba, ordered, None                 # not a single row (e.g. a grid): leave it alone
    d = cents[-1] - cents[0]
    d = d / max(np.hypot(*d), 1e-9)
    union = np.zeros(ordered[0].mask.shape, bool)
    for p in ordered:
        union |= p.mask
    ys, xs = np.nonzero(union)
    need = min_gap * max(np.ptp(xs) + 1, np.ptp(ys) + 1)
    outlines = [_outline(p.mask) for p in ordered]
    offsets = [np.zeros(2)]
    for i in range(1, n):
        off = offsets[-1].copy()
        for _ in range(12):
            gap = min(_min_dist(outlines[j] + offsets[j], outlines[i] + off) for j in range(i))
            if gap >= need:
                break
            off = off + d * (need - gap) * 1.05
        offsets.append(off)
    if max(float(np.hypot(*o)) for o in offsets) < 1.0:
        return image, rgba, ordered, None
    h, w = union.shape
    shifts = [np.round(o).astype(int) for o in offsets]
    min_x = min(0, min(s_[0] for s_ in shifts)); min_y = min(0, min(s_[1] for s_ in shifts))
    max_x = max(0, max(s_[0] for s_ in shifts)); max_y = max(0, max(s_[1] for s_ in shifts))
    W, H = w + max_x - min_x, h + max_y - min_y
    src = np.asarray(image.convert("RGB"))                       # V5: uint8; float only per blended pixel
    src_a = np.asarray(rgba.getchannel("A"), np.float32) / 255.0
    k = max(3, int(round(0.003 * max(h, w))) | 1)
    out_rgb = np.full((H, W, 3), 255.0, np.float32)
    out_a = np.zeros((H, W), np.float32)
    pieces = []
    for p, sh in zip(ordered, shifts):
        own = cv2.dilate(p.mask.astype(np.uint8), np.ones((k, k), np.uint8)) > 0
        own &= ~(union & ~p.mask)            # never carry an edge of a neighbouring (e.g. touching) piece along
        a = np.maximum(src_a * own, p.mask.astype(np.float32))
        x0, y0 = sh[0] - min_x, sh[1] - min_y
        region = (slice(y0, y0 + h), slice(x0, x0 + w))
        # DEMAISON_MEMORY_V5: blend only where this piece has alpha (a == 0 leaves the pixel unchanged anyway)
        ys_, xs_ = np.nonzero(a)
        dst = out_rgb[region]
        av = a[ys_, xs_][:, None]
        dst[ys_, xs_] = src[ys_, xs_].astype(np.float32) * av + dst[ys_, xs_] * (1.0 - av)
        del ys_, xs_, av
        out_a[region] = np.maximum(out_a[region], a)
        m = np.zeros((H, W), bool)
        m[region] = p.mask
        pieces.append(_P(p.number, m))
    np.clip(out_rgb, 0, 255, out=out_rgb)                         # V5: in place (same values)
    new_image = Image.fromarray(out_rgb.astype(np.uint8))
    del out_rgb, src
    new_rgba = new_image.convert("RGBA")
    new_rgba.putalpha(Image.fromarray(np.clip(out_a * 255, 0, 255).astype(np.uint8)))
    return new_image, new_rgba, pieces, [tuple(map(int, s_)) for s_ in shifts]


def build_canvas(image, rgba, ordered, size=CANVAS_SIZE, fill=None, spread=True, min_gap=None):
    """
    image: PIL RGB (the preflight thumbnail); rgba: its segmentation; ordered: numbered pieces (bool masks).
    -> Canvas with the products unchanged (only scaled uniformly, and moved apart along their row when they
    nearly touch) on pure white, centred.
    """
    fill = FILL if fill is None else fill
    offsets = None
    if spread:
        image, rgba, ordered, offsets = spread_pieces(image, rgba, ordered, min_gap=min_gap)
    union = np.zeros(ordered[0].mask.shape, bool)
    for p in ordered:
        union |= p.mask
    ys, xs = np.nonzero(union)
    x0, x1, y0, y1 = int(xs.min()), int(xs.max()) + 1, int(ys.min()), int(ys.max()) + 1
    k = max(3, int(round(0.003 * max(union.shape))) | 1)
    keep = cv2.dilate(union.astype(np.uint8), np.ones((k, k), np.uint8)) > 0
    alpha = (np.asarray(rgba.getchannel("A"), np.float32) / 255.0) * keep
    alpha = np.maximum(alpha, union.astype(np.float32))           # the detected pieces are fully opaque
    bw, bh = x1 - x0, y1 - y0
    scale = fill * size / max(bw, bh)
    nw, nh = max(1, int(round(bw * scale))), max(1, int(round(bh * scale)))
    ox, oy = (size - nw) // 2, (size - nh) // 2
    rgb = np.asarray(image.convert("RGB").crop((x0, y0, x1, y1)).resize((nw, nh), Image.Resampling.LANCZOS), np.float32)
    a = cv2.resize(alpha[y0:y1, x0:x1], (nw, nh), interpolation=cv2.INTER_LINEAR)[..., None]
    canvas = np.full((size, size, 3), 255, np.uint8)             # V5: float maths only in the product region
    region = rgb * a + 255.0 * (1.0 - a)
    canvas[oy:oy + nh, ox:ox + nw] = np.clip(region, 0, 255).astype(np.uint8)
    del region, rgb
    full_alpha = np.zeros((size, size), np.float32)
    full_alpha[oy:oy + nh, ox:ox + nw] = a[..., 0]
    masks = {}
    for p in ordered:
        m = cv2.resize(p.mask[y0:y1, x0:x1].astype(np.uint8), (nw, nh), interpolation=cv2.INTER_NEAREST) > 0
        full = np.zeros((size, size), bool)
        full[oy:oy + nh, ox:ox + nw] = m
        masks[p.number] = full
    out = Canvas(image=Image.fromarray(canvas), alpha=full_alpha, masks=masks, size=size)
    out.spread = offsets
    from backend.services import multi_item_gemini as mig
    pieces = [_P(n, m) for n, m in sorted(masks.items())]
    out.boxes, _ = mig._piece_boxes_and_aspects(pieces, np, cv2)
    out.geometry = mig._piece_geometry(pieces, np, cv2)
    return out


# --------------------------------------------------------------------------------------
# 2. Output validation
# --------------------------------------------------------------------------------------

@dataclass
class LocalCheck:
    status: str = "unavailable"                    # passed | failed | unavailable
    issues: list = field(default_factory=list)     # critical
    warnings: list = field(default_factory=list)   # non-blocking
    metrics: dict = field(default_factory=dict)
    transform: tuple = (1.0, 0.0, 0.0)             # scale, tx, ty  (output = scale * canvas + t)
    restorable: bool = False
    image: object = None                           # the output as an RGB array on the canvas grid


def _odd(v):
    v = max(3, int(round(v)))
    return v if v % 2 else v + 1


def _fill_holes(mask):
    m = mask.astype(np.uint8)
    h, w = m.shape
    flood = m.copy()
    ff = np.zeros((h + 2, w + 2), np.uint8)
    cv2.floodFill(flood, ff, (0, 0), 1)
    return (m | (1 - flood)).astype(bool)


def _solid(mask, size):
    """Product body mask: holes filled, thin structures (lines, text strokes) removed."""
    k = _odd(0.0065 * size)
    m = cv2.morphologyEx(mask.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    m = _fill_holes(m > 0).astype(np.uint8)
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    return m > 0


def _load_on_canvas_grid(image_bytes, size):
    with Image.open(BytesIO(image_bytes)) as src:
        im = ImageOps.exif_transpose(src).convert("RGB")
    w, h = im.size
    note = ""
    if abs(w / h - 1.0) > 0.03:
        side = max(w, h)
        sq = Image.new("RGB", (side, side), (255, 255, 255))
        sq.paste(im, ((side - w) // 2, (side - h) // 2))
        im = sq
        note = f"output was {w}x{h}, not square"
    if im.size != (size, size):
        im = im.resize((size, size), Image.Resampling.LANCZOS)
    return np.asarray(im, np.uint8), note


def _warp(mask_or_img, transform, size, nearest=True):
    s, tx, ty = transform
    M = np.float32([[s, 0, tx], [0, s, ty]])
    flags = cv2.INTER_NEAREST if nearest else cv2.INTER_LINEAR
    border = 0 if mask_or_img.ndim == 2 else (255, 255, 255)
    return cv2.warpAffine(mask_or_img, M, (size, size), flags=flags, borderValue=border)


def _segments(ink, size, min_len):
    lines = cv2.HoughLinesP(ink.astype(np.uint8) * 255, 1, np.pi / 360, threshold=max(20, int(0.6 * min_len)),
                            minLineLength=int(min_len), maxLineGap=int(0.012 * size))
    return [] if lines is None else [tuple(map(float, l)) for l in np.asarray(lines).reshape(-1, 4)]


def _union_iou(exp_union, out_body, transform, size):
    w = _warp(exp_union.astype(np.uint8), transform, size) > 0
    return float(np.logical_and(w, out_body).sum()) / max(1.0, float(np.logical_or(w, out_body).sum()))


def _align(exp_union, out_body, size):
    """Similarity transform canvas -> output (scale, tx, ty). Tries identity, moments and phase correlation."""
    ye, xe = np.nonzero(exp_union)
    yo, xo = np.nonzero(out_body)
    s = min(max(math.sqrt(out_body.sum() / max(1, exp_union.sum())), 0.7), 1.4)
    moments = (s, xo.mean() - s * xe.mean(), yo.mean() - s * ye.mean())
    (dx, dy), _ = cv2.phaseCorrelate(exp_union.astype(np.float32), out_body.astype(np.float32))
    candidates = [(1.0, 0.0, 0.0), moments, (1.0, float(dx), float(dy)),
                  (1.0, xo.mean() - xe.mean(), yo.mean() - ye.mean())]
    scored = [(_union_iou(exp_union, out_body, c, size), c) for c in candidates]
    best_iou, best = max(scored, key=lambda t: t[0])
    # local refinement: +-3 px around the best translation
    s0, tx0, ty0 = best
    for ddx in (-3, -1.5, 0, 1.5, 3):
        for ddy in (-3, -1.5, 0, 1.5, 3):
            c = (s0, tx0 + ddx, ty0 + ddy)
            iou = _union_iou(exp_union, out_body, c, size)
            if iou > best_iou + 1e-4:
                best_iou, best = iou, c
    return best


def _piece_frame(mask):
    """Long-axis frame of a piece: origin, unit axis u, normal n, length, half-width, centre offset, elongated."""
    ys, xs = np.nonzero(mask)
    pts = np.stack([xs, ys], 1).astype(np.float64)
    from backend.services.multi_item_gemini import tip_axis
    c, u, _, _, _, _ = tip_axis(pts, np)                     # tip-to-tip axis (not biased by a heavy head)
    n = np.array([-u[1], u[0]])
    if n[0] < -1e-6 or (abs(n[0]) <= 1e-6 and n[1] < 0):    # same "side" convention for every piece
        n = -n
    pu, pn = (pts - c) @ u, (pts - c) @ n
    lo, hi = float(pu.min()), float(pu.max())
    origin = c + u * lo
    (_, _), (rw, rh), _ = cv2.minAreaRect(pts.astype(np.float32))
    return {"origin": origin, "u": u, "n": n, "length": hi - lo, "half": float(np.ptp(pn)) / 2, "mask": mask,
            "mid_n": float((pn.max() + pn.min()) / 2), "elongated": max(rw, rh) / max(min(rw, rh), 1) >= 1.25,
            "pts": pts}


def _angle(a, b):
    cosang = abs(float(np.dot(a, b)))
    return math.degrees(math.acos(min(1.0, cosang)))


def _union_length(intervals, lo, hi):
    cov, total = sorted((max(lo, a), min(hi, b)) for a, b in intervals if b > lo and a < hi), 0.0
    cur_a = cur_b = None
    for a, b in cov:
        if cur_b is None or a > cur_b:
            if cur_b is not None:
                total += cur_b - cur_a
            cur_a, cur_b = a, b
        else:
            cur_b = max(cur_b, b)
    if cur_b is not None:
        total += cur_b - cur_a
    return total


def _candidates(frames, segs, size):
    """
    -> {group key: {"iv": [(t0, t1)], "length", "segs", "gap", "ids", "cov", "over"}} of plausible length lines.
    Segments of one drawn line (Hough often returns a thin line in pieces, at slightly different offsets) are
    merged when they share piece, side and direction and their offsets are within 2% of the canvas.
    """
    raw = []
    for sid, (x0, y0, x1, y1) in enumerate(segs):
        d = np.array([x1 - x0, y1 - y0], float)
        seg_len = float(np.hypot(*d))
        if seg_len < 1:
            continue
        d /= seg_len
        mid = np.array([(x0 + x1) / 2, (y0 + y1) / 2])
        for number, f in frames.items():
            if f["elongated"]:
                if _angle(d, f["u"]) > LINE_MAX_ANGLE_DEG:
                    continue
                axis, normal, length = f["u"], f["n"], f["length"]
                start = float(f["origin"] @ axis)
                pn = (f["pts"] - f["origin"]) @ normal
                m = float((mid - f["origin"]) @ normal)
            else:
                axis, normal = d, np.array([-d[1], d[0]])
                pa = f["pts"] @ axis
                start, length = float(pa.min()), float(pa.max() - pa.min())
                pn = f["pts"] @ normal
                m = float(mid @ normal)
            hi, lo = float(pn.max()), float(pn.min())
            samples = np.linspace([x0, y0], [x1, y1], 24)
            mask = f["mask"]
            inside = mask[np.clip(samples[:, 1].astype(int), 0, mask.shape[0] - 1),
                          np.clip(samples[:, 0].astype(int), 0, mask.shape[1] - 1)]
            if inside.mean() > 0.1:
                continue                                     # a line crossing the product is not a length line
            side = 1 if m > (hi + lo) / 2 else -1
            sub = f["pts"][::5]
            gap = float(min(np.min(np.hypot(sub[:, 0] - px, sub[:, 1] - py)) for px, py in samples[::3]))
            if gap > 0.35 * length + 0.05 * size:
                continue
            t0, t1 = float(np.array([x0, y0]) @ axis) - start, float(np.array([x1, y1]) @ axis) - start
            if max(t0, t1) <= 0 or min(t0, t1) >= length:
                continue
            raw.append({"piece": number, "side": side, "offset": m, "gap": gap, "axis": axis, "length": length,
                        "iv": (min(t0, t1), max(t0, t1)), "seg": (x0, y0, x1, y1), "sid": sid})
    groups, tol = {}, 0.02 * size
    for r in sorted(raw, key=lambda r: (r["piece"], r["side"], r["offset"])):
        placed = None
        for key, g in groups.items():
            if (key[0] == r["piece"] and key[1] == r["side"] and abs(g["offset"] - r["offset"]) <= tol
                    and _angle(g["axis"], r["axis"]) <= LINE_MAX_ANGLE_DEG):
                placed = g
                break
        if placed is None:
            key = (r["piece"], r["side"], len(groups), tuple(np.round(r["axis"], 2)))
            placed = groups[key] = {"iv": [], "length": r["length"], "segs": [], "gap": r["gap"], "ids": set(),
                                    "offset": r["offset"], "axis": r["axis"]}
        placed["iv"].append(r["iv"])
        placed["segs"].append(r["seg"])
        placed["ids"].add(r["sid"])
        placed["gap"] = min(placed["gap"], r["gap"])
    for g in groups.values():
        g["cov"] = _union_length(g["iv"], 0.0, g["length"]) / max(g["length"], 1.0)
        g["over"] = (max(0.0, -min(a for a, _ in g["iv"])), max(0.0, max(b for _, b in g["iv"]) - g["length"]))
    return groups


def _find_length_lines(frames, segs, size):
    """
    Assign detected straight lines to products. A line that sits between two neighbouring products is a
    candidate for both; it is given to the product whose extent it matches best (interval IoU of the line's
    projection with the product's own length, i.e. the line starts and ends where THAT product starts and
    ends), then to the closer one. Each line is used by one product only (greedy, best match first).
    -> piece -> (coverage, overshoot, length, segments).
    """
    groups = _candidates(frames, segs, size)
    scored = []
    for key, g in groups.items():
        lo = min(a for a, _ in g["iv"])
        hi = max(b for _, b in g["iv"])
        inter = max(0.0, min(hi, g["length"]) - max(lo, 0.0))
        union = max(hi, g["length"]) - min(lo, 0.0)
        match = inter / max(union, 1.0)
        scored.append((round(match, 3), -g["gap"], key))
    scored.sort(reverse=True)
    used, out = set(), {}
    for match, _, key in scored:
        number, g = key[0], groups[key]
        if number in out or g["ids"] & used:
            continue
        used |= g["ids"]
        out[number] = (g["cov"], g["over"], g["length"], g["segs"])
    return out


def _second_line(frames, segs, size, number, first_segs):
    """Compact (round/square) items: coverage of the best line in a clearly different direction (the width line)."""
    if not first_segs:
        return 0.0
    x0, y0, x1, y1 = first_segs[0]
    d0 = np.array([x1 - x0, y1 - y0], float)
    d0 /= max(np.hypot(*d0), 1e-9)
    best = 0.0
    for (n, side, _, axis), g in _candidates({number: frames[number]}, segs, size).items():
        if _angle(np.array(axis, float) / max(np.hypot(*axis), 1e-9), d0) >= 60:
            best = max(best, g["cov"])
    return best


def validate_output(canvas, image_bytes, items=None):
    """Deterministic checks of Gemini's multi-item dimension image against the prepared canvas -> LocalCheck."""
    check = LocalCheck()
    try:
        return _validate(canvas, image_bytes, items, check)
    except Exception as exc:                      # never break the request; never report "passed" either
        check.status = "unavailable"
        check.warnings.append(f"local image checks could not run ({type(exc).__name__})")
        return check


def _validate(canvas, image_bytes, items, check):
    size = canvas.size
    names = {}
    for index, item in enumerate(items or [], 1):
        names[item.piece if getattr(item, "piece", None) is not None else index] = item.name
    out, note = _load_on_canvas_grid(image_bytes, size)
    check.image = out
    if note:
        check.warnings.append(note)
    gray = cv2.cvtColor(out, cv2.COLOR_RGB2GRAY)

    # ---- background ------------------------------------------------------------------
    band = max(4, int(0.03 * size))
    ring = np.concatenate([gray[:band].ravel(), gray[-band:].ravel(), gray[:, :band].ravel(), gray[:, -band:].ravel()])
    check.metrics["background_median"] = float(np.median(ring))
    if np.median(ring) < BG_MIN_MEDIAN or (ring < 200).mean() > BG_MAX_DARK:
        check.issues.append("the background is not clean white")

    # ---- product bodies and alignment ------------------------------------------------
    # Thin dark strokes (measurement lines, label text) are separated from the products FIRST. Otherwise a
    # line drawn close to a product is merged into its body by the closing / hole-filling below, and the
    # line is then never measured (found on the client's cutlery reference). Thick dark product parts such as
    # black handles survive the opening and stay product.
    sat_px = out.max(axis=2).astype(np.int16) - out.min(axis=2).astype(np.int16)   # V5: int16, same values
    ink_all = (gray < 165) & (sat_px < 70)
    thick = cv2.morphologyEx(ink_all.astype(np.uint8), cv2.MORPH_OPEN,
                             cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (_odd(0.008 * size),) * 2)) > 0
    thin_ink = ink_all & ~(cv2.dilate(thick.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0)
    check.metrics["thin_ink_px"] = int(thin_ink.sum())
    fg = (out.min(axis=2) < 228) & ~thin_ink
    out_body = _solid(fg, size)
    exp_masks = {n: _solid(m, size) for n, m in canvas.masks.items()}
    exp_union = np.zeros((size, size), bool)
    for m in exp_masks.values():
        exp_union |= m
    a_exp, a_out = exp_union.sum(), out_body.sum()
    if a_out < 0.3 * a_exp:
        check.issues.append("the products are missing or unrecognisable in the image")
        check.status = "failed"
        return check
    s, tx, ty = _align(exp_union, out_body, size)
    check.transform = (s, tx, ty)
    ye, xe = np.nonzero(exp_union)
    check.metrics["scale"] = round(s, 3)
    check.metrics["shift_px"] = round(math.hypot(tx + (s - 1) * xe.mean(), ty + (s - 1) * ye.mean()), 1)
    if abs(s - 1) > 0.06 or check.metrics["shift_px"] > 0.02 * size:
        check.warnings.append("the products were moved or resized on the canvas")
    warped = {n: _warp(m.astype(np.uint8), check.transform, size) > 0 for n, m in exp_masks.items()}
    raw_warped = {n: _warp(m.astype(np.uint8), check.transform, size) > 0 for n, m in canvas.masks.items()}
    # A dark stroke drawn ACROSS a product would otherwise cut that product in two (the stroke is removed as
    # "thin ink" above) and the product would be reported missing. Ink lying inside a product's own outline is
    # part of that product's region for counting and shape; it is reported separately as a mark over the product.
    inside_union = np.zeros((size, size), bool)
    for m in raw_warped.values():
        inside_union |= m
    if (thin_ink & inside_union).any():
        out_body = _solid(fg | (thin_ink & inside_union), size)

    # ---- count and shape ----------------------------------------------------------------
    count, labels, stats, _ = cv2.connectedComponentsWithStats(out_body.astype(np.uint8), connectivity=8)
    min_area = PHANTOM_MIN_FRACTION * min(int(m.sum()) for m in warped.values())
    blobs = [i for i in range(1, count) if stats[i, cv2.CC_STAT_AREA] >= min_area]
    claimed = set()
    shape_ok = True
    rendered = {}                                 # piece -> its own body as rendered in the output (when separable)
    for number, m in sorted(warped.items()):
        name = names.get(number, f"piece {number}")
        overlaps = {b: int(np.logical_and(labels == b, m).sum()) for b in blobs}
        best = max(overlaps, key=overlaps.get) if overlaps else None
        if best is None or overlaps[best] < 0.3 * m.sum():
            check.issues.append(f"Piece {number} ({name}) is missing or was moved")
            shape_ok = False
            continue
        claimed.update(b for b, v in overlaps.items() if v >= 0.3 * stats[b, cv2.CC_STAT_AREA])
        blob = labels == best
        others = [k for k in warped if k != number]
        if any(np.logical_and(blob, warped[k]).sum() > 0.3 * warped[k].sum() for k in others):
            check.warnings.append(f"Piece {number} ({name}) touches another product in the image")
            blob = np.logical_and(blob, cv2.dilate(m.astype(np.uint8), np.ones((15, 15), np.uint8)) > 0)
        else:
            rendered[number] = blob
        iou = float(np.logical_and(blob, m).sum()) / max(1, float(np.logical_or(blob, m).sum()))
        check.metrics[f"iou_{number}"] = round(iou, 3)
        if iou < SHAPE_FAIL_IOU:
            check.issues.append(f"Piece {number} ({name}) changed shape or size (match {round(iou * 100)}%)")
            shape_ok = False
        elif iou < SHAPE_WARN_IOU:
            check.warnings.append(f"Piece {number} ({name}) differs slightly from the original (match {round(iou * 100)}%)")
    extra = [b for b in blobs if b not in claimed]
    # Black/neutral ink masses smaller than a product are overlapping labels or thick strokes, not objects.
    sat = out.max(axis=2).astype(np.int16) - out.min(axis=2).astype(np.int16)
    smallest = min(int(m.sum()) for m in warped.values())
    ink_masses = [b for b in extra if stats[b, cv2.CC_STAT_AREA] < 0.6 * smallest
                  and np.mean((gray[labels == b] < 110) & (sat[labels == b] < 40)) >= 0.6]
    if ink_masses:
        check.warnings.append("labels or lines overlap each other")
    extra = [b for b in extra if b not in ink_masses]
    if extra:
        check.issues.append(f"{len(extra)} unexpected object(s) or shape(s) appear in the image")
    check.metrics["objects_found"] = len(blobs)

    # ---- ink: lines and labels outside the products ------------------------------------
    body_union = out_body.copy()
    for m in raw_warped.values():
        body_union |= m
    keep_out = cv2.dilate(body_union.astype(np.uint8), np.ones((_odd(0.004 * size),) * 2, np.uint8)) > 0
    sat_all = out.max(axis=2).astype(np.int16) - out.min(axis=2).astype(np.int16)
    ink = (gray < 165) & (sat_all < 70) & ~keep_out
    # Lines are judged against each product AS RENDERED (what the customer sees): a line must follow and span
    # the product in the image. Product changes are judged separately above (shape match). A piece that touches
    # another one cannot be separated, so its original outline (aligned) is used instead.
    frames = {}
    for n, m in raw_warped.items():
        own = rendered.get(n)
        use = own if own is not None and own.sum() >= 0.5 * max(1, m.sum()) else m
        if use.any():
            frames[n] = _piece_frame(use)
    shortest = min((f["length"] for f in frames.values()), default=0.1 * size)
    long_segs = _segments(ink, size, max(0.02 * size, min(0.06 * size, 0.6 * shortest)))
    short_segs = _segments(ink, size, max(10, 0.012 * size))

    def nearest_piece(p0, p1):
        mid = (np.array(p0) + np.array(p1)) / 2
        best, dist = None, 1e18
        for number, f in frames.items():
            d = float(np.min(np.hypot(f["pts"][::7, 0] - mid[0], f["pts"][::7, 1] - mid[1])))
            if d < dist:
                best, dist = number, d
        return best, dist

    # ---- DEMAISON_MULTI_DIM_GUIDES_V1: guide marks left in the image / strokes off their planned path ----
    plan = getattr(canvas, "plan", None)
    if plan is not None:
        from backend.services import multi_item_guides as guides
        product_union = np.zeros((size, size), bool)
        for m in raw_warped.values():
            product_union |= m
        residue = guides.guide_residue(out, cv2.dilate(product_union.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0)
        check.metrics["guide_residue_px"] = residue
        if residue > max(150, 0.00008 * size * size):
            check.issues.append("magenta layout guides were left in the image")
        for stroke in guides.plan_adherence(plan, long_segs + short_segs):
            check.warnings.append(f"Piece {stroke.piece} ({stroke.name}): the {stroke.role} line is not on its planned place")

    found = _find_length_lines(frames, long_segs, size)
    line_pixels = np.zeros((size, size), np.uint8)
    for number, f in sorted(frames.items()):
        name = names.get(number, f"piece {number}")
        hit = found.get(number)
        if hit is None:
            check.issues.append(f"Piece {number} ({name}): no length line found running parallel along it")
            check.metrics[f"line_{number}"] = 0.0
            continue
        cov, over, length, segs = hit
        check.metrics[f"line_{number}"] = round(cov, 3)
        for x0, y0, x1, y1 in segs:
            cv2.line(line_pixels, (int(x0), int(y0)), (int(x1), int(y1)), 1, _odd(0.006 * size))
        if cov < LINE_MIN_COVERAGE:
            check.issues.append(f"Piece {number} ({name}): length line missing or far too short ({round(cov * 100)}% of the item)")
        elif cov < LINE_OK_COVERAGE:
            check.issues.append(f"Piece {number} ({name}): length line is incomplete (covers {round(cov * 100)}% of the item)")
        if max(over) > LINE_MAX_OVERSHOOT * length:
            check.warnings.append(f"Piece {number} ({name}): length line runs well past the end of the item")
        if not f["elongated"]:
            # A round or square item cannot tell its length line from its width line by direction:
            # require a second full line in a clearly different direction.
            cov2 = _second_line(frames, long_segs, size, number, segs)
            check.metrics[f"line2_{number}"] = round(cov2, 3)
            if cov2 < LINE_OK_COVERAGE:
                check.issues.append(
                    f"Piece {number} ({name}): only one complete measurement line found (length and width expected)")
        # width line: a short stroke roughly perpendicular to the long axis, nearest to this piece
        if f["elongated"]:
            ok = False
            for x0, y0, x1, y1 in short_segs:
                d = np.array([x1 - x0, y1 - y0])
                seg_len = float(np.hypot(*d))
                if seg_len < 1 or seg_len > 0.5 * f["length"]:
                    continue
                owner, dist = nearest_piece((x0, y0), (x1, y1))
                if owner == number and dist < 0.12 * size and _angle(d / seg_len, f["u"]) > 60:
                    ok = True
                    break
            if not ok:
                check.warnings.append(f"Piece {number} ({name}): no width line found")

    # ---- labels: ink that is not a detected line ---------------------------------------
    text_ink = ink & ~(cv2.dilate(line_pixels, np.ones((5, 5), np.uint8)) > 0)
    clusters = cv2.dilate(text_ink.astype(np.uint8), np.ones((_odd(0.012 * size),) * 2, np.uint8))
    n_cl, cl_labels, cl_stats, cl_cent = cv2.connectedComponentsWithStats(clusters, connectivity=8)
    label_boxes = [(cl_cent[i], cl_stats[i]) for i in range(1, n_cl) if cl_stats[i, cv2.CC_STAT_AREA] >= 0.0002 * size * size]
    check.metrics["label_clusters"] = len(label_boxes)
    for number, f in sorted(frames.items()):
        if check.metrics.get(f"line_{number}", 0) < LINE_MIN_COVERAGE:
            continue
        centre = f["pts"].mean(0)
        reach = 0.6 * f["length"] + 0.12 * size
        if not any(np.hypot(*(c - centre)) <= reach for c, _ in label_boxes):
            check.warnings.append(f"Piece {number} ({names.get(number, number)}): no label text found near its line")

    # ---- marks drawn over products -------------------------------------------------------
    canvas_on_grid = _warp(np.asarray(canvas.image), check.transform, size, nearest=False)
    cg = cv2.cvtColor(canvas_on_grid, cv2.COLOR_RGB2GRAY).astype(np.int16)
    for number, m in sorted(raw_warped.items()):
        inner = cv2.erode(m.astype(np.uint8), np.ones((7, 7), np.uint8)) > 0
        if inner.sum() < 50:
            continue
        darker = (cg - gray.astype(np.int16) > 90) & inner
        if darker.mean() > 0 and darker.sum() / inner.sum() > 0.01:
            check.warnings.append(f"Piece {number} ({names.get(number, number)}): lines or marks were drawn over the product")
        # V5: only the product's inner pixels, int16 (identical mean, a fraction of the memory)
        diff = np.abs(canvas_on_grid[inner].astype(np.int16) - out[inner].astype(np.int16)).mean()
        check.metrics[f"colour_diff_{number}"] = round(float(diff), 1)
        if diff > 45:
            check.warnings.append(f"Piece {number} ({names.get(number, number)}): colour or finish changed")

    check.restorable = shape_ok and not extra and abs(s - 1) <= 0.12
    check.status = "failed" if check.issues else "passed"
    return check


# --------------------------------------------------------------------------------------
# 3. Restore the original product pixels (no drawing)
# --------------------------------------------------------------------------------------

def restore_enabled():
    return os.getenv("DEMAISON_MULTI_DIM_RESTORE_PRODUCTS", "1").strip() != "0"


def restore_products(canvas, check):
    """-> PNG bytes with the original product pixels composited back, or None when not safe."""
    try:
        if not check.restorable or check.image is None:
            return None
        size = canvas.size
        src = _warp(np.asarray(canvas.image), check.transform, size, nearest=False).astype(np.float32)
        a = _warp(canvas.alpha, check.transform, size, nearest=False)
        a = cv2.dilate(a, np.ones((3, 3), np.uint8))
        a = np.clip(cv2.GaussianBlur(a, (0, 0), 1.2), 0, 1)
        a[a < 0.02] = 0.0                                     # pixels away from the products stay exactly Gemini's
        a = a[..., None]
        out = check.image.astype(np.float32) * (1 - a) + src * a
        buf = BytesIO()
        Image.fromarray(np.clip(out, 0, 255).astype(np.uint8)).save(buf, "PNG")
        return buf.getvalue()
    except Exception:
        return None


def summary(check):
    """Short seller-facing text (ASCII), critical issues first."""
    import re
    parts = check.issues + check.warnings
    return re.sub(r"[^\x20-\x7e]", "?", "Image checks: " + "; ".join(parts[:5]))[:240] if parts else ""
