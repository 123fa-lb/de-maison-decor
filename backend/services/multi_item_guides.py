# DEMAISON_MULTI_DIM_GUIDES_V1
"""
Multi-item DIMENSION: free local LAYOUT PLAN + guide marks for Gemini.

WHY (real production evidence, 2026-11-23)
------------------------------------------
On the seller's 4-piece serving set, Gemini drew complete length lines only for the two OUTER pieces
(free space on the outside) and, for the two MIDDLE pieces, only the short width line under the head -
it even wrote piece 3's length ("26 cm") on that width line. The prompt already said "span the complete
item from tip to tip", "always on the same side", "never omit the middle pieces"; text alone did not
make the model find room for a line in the gap between two neighbouring products.

WHAT THIS DOES
--------------
1. plan_annotations(): from the exact product masks on the prepared canvas, compute WHERE every stroke
   and label must go - each length line parallel to its piece, spanning tip to tip, in the free space
   beside it; each width line across the wide end; each height/depth line beyond the other end; a label
   box beside every stroke - and check that no stroke or label touches a product, another stroke or
   another label, and that everything stays inside the canvas.
2. render_guides(): a COPY of the canvas with thin MAGENTA guide marks at exactly those places (a line
   for every stroke, an outline box for every label). Gemini receives this copy.
3. guide_prompt(): tells Gemini to replace every magenta guide line by one thin black line on exactly the
   same path, write the listed value inside each box, and remove every trace of magenta.
4. guide_residue() / plan_adherence(): free checks of the result - magenta left in the image is a
   critical failure (it would be locally drawn marks in a deliverable); strokes far from their planned
   path are reported.

The measurement lines and labels in the DELIVERED image are still drawn by Gemini. Local code draws
nothing into the deliverable: the guide copy is only the instruction image, and residue fails the image.
Switch off with DEMAISON_MULTI_DIM_GUIDES=0 (then the canvas is sent clean, as in v2).
"""

import math
import os
from dataclasses import dataclass, field

import cv2
import numpy as np
from PIL import Image

GUIDE_RGB = (255, 0, 255)          # magenta: never a measurement colour, rare on products
GAP = 0.020                        # stroke distance from its product, fraction of the canvas
MIN_GAP = 0.010
LABEL_H = 0.026                    # label text height, fraction of the canvas (about 27 px on a 1024 output)
CLEAR = 0.008                      # minimum free space around products / between elements
EDGE = 0.025                       # keep everything this far inside the canvas


def guides_enabled():
    return os.getenv("DEMAISON_MULTI_DIM_GUIDES", "1").strip() != "0"


@dataclass
class Stroke:
    piece: int
    name: str
    role: str                       # length | width | height | depth
    text: str                       # exact label text
    p0: tuple                       # canvas px
    p1: tuple
    label_centre: tuple
    label_size: tuple               # (w, h) px
    label_angle: float              # degrees, text baseline direction (kept upright)
    ok: bool = True                 # False = could not be placed without touching something


@dataclass
class Plan:
    size: int
    strokes: list = field(default_factory=list)
    conflicts: list = field(default_factory=list)
    side: int = 1

    def for_piece(self, piece):
        return [s for s in self.strokes if s.piece == piece]


# --------------------------------------------------------------------------------------
# Geometry helpers
# --------------------------------------------------------------------------------------

def _frame(mask):
    from backend.services.multi_item_gemini import tip_axis
    ys, xs = np.nonzero(mask)
    pts = np.stack([xs, ys], 1).astype(np.float64)
    if len(pts) > 6000:
        pts = pts[:: len(pts) // 6000 + 1]
    c, u, _, _, lo, hi = tip_axis(pts, np)
    if u[0] < 0 or (abs(u[0]) < 1e-6 and u[1] < 0):      # deterministic direction: left -> right
        u = -u
        lo, hi = -hi, -lo
    n = np.array([-u[1], u[0]])
    pu = (pts - c) @ u
    pn = (pts - c) @ n
    # DEMAISON_DIMENSION_LOCAL_V4: compact (round / square) pieces have no meaningful long axis - measure them
    # level (length across, width at the side) instead of along an arbitrary diagonal.
    if (hi - lo) < 1.25 * max(float(np.ptp(pn)), 1.0):
        u = np.array([1.0, 0.0])
        n = np.array([0.0, 1.0])
        pu = (pts - c) @ u
        pn = (pts - c) @ n
        lo, hi = float(pu.min()), float(pu.max()) + 1.0
    span = max(hi - lo, 1.0)
    near_lo, near_hi = pu < lo + 0.25 * span, pu > hi - 0.25 * span
    w_lo = float(np.ptp(pn[near_lo])) if near_lo.any() else 0.0
    w_hi = float(np.ptp(pn[near_hi])) if near_hi.any() else 0.0
    wide = 0 if w_lo > w_hi * 1.1 else 1 if w_hi > w_lo * 1.1 else 1
    elongated = span >= 1.25 * max(float(np.ptp(pn)), 1.0)
    if not elongated:                               # compact piece: the cross line spans its whole extent
        allp = np.ones(len(pu), bool)
        near_lo = near_hi = allp
    return {"c": c, "u": u, "n": n, "lo": lo, "hi": hi, "pu": pu, "pn": pn,
            "ends": {0: (near_lo, lo), 1: (near_hi, hi)}, "wide": wide,
            "elongated": elongated}


def _upright(angle_deg):
    a = (angle_deg + 180.0) % 360.0 - 180.0
    if a > 90:
        a -= 180
    if a < -90:
        a += 180
    return a


def _label_box(text, size):
    h = LABEL_H * size
    w = (0.58 * len(text) + 0.6) * h
    return w, h * 1.35


def _rect_poly(centre, wh, angle_deg):
    return cv2.boxPoints(((float(centre[0]), float(centre[1])), (float(wh[0]), float(wh[1])), float(angle_deg)))


class _Raster:
    """Occupancy grid at reduced resolution for fast collision tests."""

    def __init__(self, size, scale=4):
        self.size, self.s = size, scale
        self.grid = np.zeros((size // scale + 1, size // scale + 1), np.uint8)

    def _draw(self, target, stroke=None, poly=None, pad=0):
        k = self.s
        if stroke is not None:
            p0, p1 = stroke
            t = max(1, int(round((2 * pad) / k)) + 1)
            cv2.line(target, (int(p0[0] / k), int(p0[1] / k)), (int(p1[0] / k), int(p1[1] / k)), 1, t)
        if poly is not None:
            pts = (np.asarray(poly) / k).astype(np.int32)
            cv2.fillConvexPoly(target, pts, 1)
            if pad:
                cv2.polylines(target, [pts], True, 1, max(1, int(round(2 * pad / k))))

    def hits(self, stroke=None, poly=None, pad=0):
        probe = np.zeros_like(self.grid)
        self._draw(probe, stroke, poly, pad)
        return bool((probe & self.grid).any())

    def add(self, stroke=None, poly=None, pad=0):
        self._draw(self.grid, stroke, poly, pad)


def _inside(points, size):
    m = EDGE * size
    pts = np.asarray(points, float).reshape(-1, 2)
    return bool((pts >= m).all() and (pts <= size - m).all())


# --------------------------------------------------------------------------------------
# Planning
# --------------------------------------------------------------------------------------

def _length_candidate(f, side, gap, text, size):
    off = float((side * f["pn"]).max()) + gap
    p0 = f["c"] + f["u"] * f["lo"] + f["n"] * side * off
    p1 = f["c"] + f["u"] * f["hi"] + f["n"] * side * off
    w, h = _label_box(text, size)
    centre = (p0 + p1) / 2 + f["n"] * side * (0.008 * size + h / 2)
    angle = _upright(math.degrees(math.atan2(f["u"][1], f["u"][0])))
    return p0, p1, centre, (w, h), angle


def _cross_candidate(f, end, gap, text, size, min_len, extra=0.0):
    near, t = f["ends"][end]
    outward = -1.0 if end == 0 else 1.0
    pn = f["pn"][near] if near.any() else f["pn"]
    lo_n, hi_n = float(pn.min()), float(pn.max())
    if hi_n - lo_n < min_len:
        mid = (lo_n + hi_n) / 2
        lo_n, hi_n = mid - min_len / 2, mid + min_len / 2
    along = t + outward * (gap + extra)
    base = f["c"] + f["u"] * along
    p0, p1 = base + f["n"] * lo_n, base + f["n"] * hi_n
    w, h = _label_box(text, size)
    centre = (p0 + p1) / 2 + f["u"] * outward * (0.008 * size + h / 2)
    angle = _upright(math.degrees(math.atan2(f["n"][1], f["n"][0])))
    return p0, p1, centre, (w, h), angle


def plan_annotations(canvas, items):
    """
    canvas: multi_item_canvas.Canvas (masks per piece on the square canvas); items: parsed seller items.
    -> Plan. Never raises for a normal canvas; unplaceable strokes are kept (best effort) with ok=False
    and listed in plan.conflicts.
    """
    from backend.services.multi_item_gemini import measurement_spec
    size = canvas.size
    spec = {row["piece"]: row for row in measurement_spec(items)}
    frames = {n: _frame(m) for n, m in canvas.masks.items() if m.any()}
    products = np.zeros((size, size), np.uint8)
    for m in canvas.masks.values():
        products |= m.astype(np.uint8)
    clear = int(round(CLEAR * size))

    best = None
    for side in (1, -1):
        plan = _place_all(frames, spec, products, size, side, clear)
        score = (len(plan.conflicts), side != 1)
        if best is None or score < best[0]:
            best = (score, plan)
    return best[1]


def _place_all(frames, spec, products, size, side, clear):
    grid = _Raster(size)
    grid.grid = cv2.resize(cv2.dilate(products, np.ones((2 * clear + 1, 2 * clear + 1), np.uint8)),
                           grid.grid.shape[::-1], interpolation=cv2.INTER_NEAREST)
    plan = Plan(size=size, side=side)
    # Pass 1: every LENGTH line first (all on the same side when possible, like the reference), so the short
    # strokes placed in pass 2 adapt to them - not the other way round.
    for piece in sorted(spec):
        row, f = spec[piece], frames.get(piece)
        if f is None:
            plan.conflicts.append(f"Piece {piece}: not found on the canvas")
            continue
        if "length" in row:
            placed = None
            for s in (side, -side):
                for gap in (GAP * size, (GAP + MIN_GAP) / 2 * size, MIN_GAP * size):
                    p0, p1, lc, lwh, la = _length_candidate(f, s, gap, row["length"], size)
                    poly = _rect_poly(lc, lwh, la)
                    if _inside([p0, p1], size) and _inside(poly, size) and not grid.hits((p0, p1)) \
                            and not grid.hits(poly=poly):
                        placed = (p0, p1, lc, lwh, la)
                        break
                if placed:
                    break
            ok = placed is not None
            if not ok:
                placed = _length_candidate(f, side, GAP * size, row["length"], size)
                plan.conflicts.append(f"Piece {piece} ({row['name']}): no clear space for the length line")
            p0, p1, lc, lwh, la = placed
            grid.add((p0, p1), pad=clear)
            grid.add(poly=_rect_poly(lc, lwh, la), pad=clear)
            plan.strokes.append(Stroke(piece, row["name"], "length", row["length"], tuple(p0), tuple(p1),
                                       tuple(lc), lwh, la, ok))
    # Pass 2: width at the wide end; height / depth at the other end (depth further out if both)
    for piece in sorted(spec):
        row, f = spec[piece], frames.get(piece)
        if f is None:
            continue
        jobs = []
        if "width" in row:
            jobs.append(("width", f["wide"], 0.0))
        other = 1 - f["wide"]
        extra = 0.0
        for role in ("height", "depth"):
            if role in row:
                jobs.append((role, other, extra))
                extra += 0.06 * size
        for role, end, extra_out in jobs:
            text = row[role]
            min_len = 0.03 * size
            placed = None
            for gap in (GAP * size, 1.6 * GAP * size, MIN_GAP * size):
                for e in (end, 1 - end):
                    p0, p1, lc, lwh, la = _cross_candidate(f, e, gap, text, size, min_len, extra_out)
                    poly = _rect_poly(lc, lwh, la)
                    if _inside([p0, p1], size) and _inside(poly, size) and not grid.hits((p0, p1)) \
                            and not grid.hits(poly=poly):
                        placed = (p0, p1, lc, lwh, la)
                        break
                if placed:
                    break
            ok = placed is not None
            if not ok:
                placed = _cross_candidate(f, end, GAP * size, text, size, min_len, extra_out)
                plan.conflicts.append(f"Piece {piece} ({row['name']}): no clear space for the {role} line")
            p0, p1, lc, lwh, la = placed
            grid.add((p0, p1), pad=clear)
            grid.add(poly=_rect_poly(lc, lwh, la), pad=clear)
            plan.strokes.append(Stroke(piece, row["name"], role, text, tuple(p0), tuple(p1), tuple(lc), lwh, la, ok))
    order = {"length": 0, "width": 1, "height": 2, "depth": 3}
    plan.strokes.sort(key=lambda st: (st.piece, order[st.role]))
    return plan


# --------------------------------------------------------------------------------------
# Guide image and prompt
# --------------------------------------------------------------------------------------

def render_guides(canvas, plan):
    """-> PIL RGB copy of the canvas with magenta guide lines and label boxes (instruction image only)."""
    img = np.asarray(canvas.image.convert("RGB")).copy()
    t = max(3, int(round(0.0026 * plan.size)))
    for s in plan.strokes:
        cv2.line(img, tuple(int(round(v)) for v in s.p0), tuple(int(round(v)) for v in s.p1), GUIDE_RGB, t, cv2.LINE_AA)
        poly = _rect_poly(s.label_centre, s.label_size, s.label_angle).astype(np.int32)
        cv2.polylines(img, [poly], True, GUIDE_RGB, max(2, t - 1), cv2.LINE_AA)
    return Image.fromarray(img)


def guide_jpeg(canvas, plan, quality=95):
    from io import BytesIO
    buf = BytesIO()
    render_guides(canvas, plan).save(buf, "JPEG", quality=quality, subsampling=0)
    return buf.getvalue()


def _pc(p, size):
    return f"({p[0] / size * 100:.1f}%, {p[1] / size * 100:.1f}%)"


def guide_prompt(plan):
    """The GUIDE section of the image prompt: one entry per guide, in piece order."""
    size = plan.size
    rows = []
    for i, s in enumerate(plan.strokes, 1):
        kind = {"length": "length line along the piece, tip to tip", "width": "short width line across its wide end",
                "height": "short height line", "depth": "short depth line"}[s.role]
        rows.append(f"- Guide {i} = Piece {s.piece} ({s.name}) {kind}: black line from {_pc(s.p0, size)} to "
                    f"{_pc(s.p1, size)}; write \"{s.text}\" in the magenta box centred at {_pc(s.label_centre, size)}")
    return (f"LAYOUT GUIDES - the image you are editing contains {len(plan.strokes)} thin MAGENTA guide lines and "
            f"{len(plan.strokes)} small MAGENTA outline boxes, placed in the empty white space by a layout engine that "
            "measured every product. They are instructions, NOT part of the finished picture:\n"
            "- Replace EVERY magenta guide line with ONE thin solid black straight line lying exactly on it: same start "
            "point, same end point, same angle, full length. Never shorten, move, merge or skip a guide - the guides "
            "beside the middle pieces are just as required as the outer ones.\n"
            "- Inside EVERY magenta box write exactly its listed label in black, centred in the box and running "
            "parallel to its line; then remove the box outline.\n"
            "- Afterwards no magenta (pink/purple) pixel may remain anywhere; where a guide was, the background is "
            "pure white except for the new black line or label.\n"
            + "\n".join(rows))


# --------------------------------------------------------------------------------------
# Free checks of the result
# --------------------------------------------------------------------------------------

def magenta_mask(rgb):
    r, g, b = (rgb[..., i].astype(np.int16) for i in range(3))
    return (r > 150) & (b > 130) & (g < 120) & (r - g > 70) & (b - g > 60)


def guide_residue(image_rgb, product_union=None):
    """-> number of magenta pixels outside the products (product colours are not judged)."""
    m = magenta_mask(np.asarray(image_rgb))
    if product_union is not None and product_union.shape == m.shape:
        m &= ~product_union
    return int(m.sum())


def plan_adherence(plan, segments, tolerance=0.02, min_cover=0.8):
    """
    segments: detected dark straight segments (x0, y0, x1, y1) on the canvas grid.
    -> list of strokes (Stroke) that have NO drawn line near their planned path.
    """
    size = plan.size
    tol = tolerance * size
    missing = []
    for s in plan.strokes:
        p0, p1 = np.array(s.p0, float), np.array(s.p1, float)
        L = float(np.hypot(*(p1 - p0)))
        if L < 1:
            continue
        u = (p1 - p0) / L
        n = np.array([-u[1], u[0]])
        covered = []
        for x0, y0, x1, y1 in segments:
            a, b = np.array([x0, y0], float), np.array([x1, y1], float)
            d = b - a
            dl = float(np.hypot(*d))
            if dl < 4:
                continue
            if abs(float(np.dot(d / dl, u))) < math.cos(math.radians(8)):
                continue
            if max(abs(float(np.dot(a - p0, n))), abs(float(np.dot(b - p0, n)))) > tol:
                continue
            t0, t1 = sorted((float(np.dot(a - p0, u)), float(np.dot(b - p0, u))))
            t0, t1 = max(t0, 0.0), min(t1, L)
            if t1 > t0:
                covered.append((t0, t1))
        covered.sort()
        total, end = 0.0, -1.0
        for t0, t1 in covered:
            if t1 <= end:
                continue
            total += t1 - max(t0, end)
            end = t1
        if total < min_cover * L:
            missing.append(s)
    return missing
