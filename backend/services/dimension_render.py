# DEMAISON_DIMENSION_LOCAL_V4
"""
Deterministic measurement graphics for dimension images (single products and multi-product sets).

WHY
---
Real paid Gemini runs kept writing wrong measurement text ("8 cm" -> "8 m", "8.5 cm" -> "30 cm"), duplicating
labels, adding or dropping lines and attaching values to the wrong product. The seller has authorised a hybrid
approach: product pixels come from the seller's own photo (cut out and placed on white), and every line,
arrowhead, number and unit is drawn HERE from the exact typed values. Gemini never writes measurement text,
so it cannot misspell it.

WHAT THIS MODULE DOES
---------------------
* AnnotationLayer - anti-aliased (3x supersampled) black lines, arrowheads and rotated labels on a separate
  layer that is composited onto the canvas only where it has ink. Every element keeps its own mask so the
  result can be audited element by element.
* layout_single()  - dynamic placement for ONE product from its real outline (height, length/width,
  breadth/depth, diameter - only the values the seller entered).
* render_plan()    - draws a multi_item_guides.Plan (multi-product sets, reference style: no arrowheads).
* audit()          - deterministic verification of the FINAL pixels: element count, exact label strings,
  label legibility, product pixels unchanged, no ink on any product, no overlaps, nothing outside the canvas,
  every label nearest to its own line, every line nearest to its own product, length coverage, and no stray
  marks anywhere else in the image.
"""

import math
from dataclasses import dataclass, field

import numpy as np
from PIL import Image, ImageDraw

from backend.services import label_text

INK = (20, 20, 20)
SS = 3                                   # supersampling factor of the annotation layer


# --------------------------------------------------------------------------------------
# Annotation layer
# --------------------------------------------------------------------------------------

@dataclass
class Element:
    kind: str                            # "line" | "label"
    role: str                            # height | width | depth | diameter | length
    piece: int
    text: str
    box: tuple                           # (x0, y0, x1, y1) final-resolution box of the mask
    mask: np.ndarray                     # uint8 0..255, same shape as the box
    p0: tuple = None                     # lines: end points (final px)
    p1: tuple = None
    centre: tuple = None                 # labels
    angle: float = 0.0
    arrows: bool = False

    def full_mask(self, size):
        out = np.zeros((size[1], size[0]), np.uint8)
        x0, y0, x1, y1 = self.box
        out[y0:y1, x0:x1] = self.mask
        return out


def _unit(dx, dy):
    L = math.hypot(dx, dy) or 1.0
    return dx / L, dy / L


class AnnotationLayer:
    def __init__(self, size):
        self.size = tuple(size)
        self.elements = []

    # ---- element rasterisation -------------------------------------------------------------
    def _rasterise(self, polys, pad=4):
        """polys: list of point lists in final px. -> (box, mask) at final resolution, anti-aliased."""
        pts = np.concatenate([np.asarray(p, float) for p in polys])
        x0 = max(0, int(math.floor(pts[:, 0].min())) - pad)
        y0 = max(0, int(math.floor(pts[:, 1].min())) - pad)
        x1 = min(self.size[0], int(math.ceil(pts[:, 0].max())) + pad)
        y1 = min(self.size[1], int(math.ceil(pts[:, 1].max())) + pad)
        w, h = max(1, x1 - x0), max(1, y1 - y0)
        img = Image.new("L", (w * SS, h * SS), 0)
        dr = ImageDraw.Draw(img)
        for poly in polys:
            dr.polygon([((x - x0) * SS, (y - y0) * SS) for x, y in poly], fill=255)
        small = img.reduce(SS)
        return (x0, y0, x0 + w, y0 + h), np.asarray(small, np.uint8)

    def line(self, p0, p1, width, role, piece=0, text="", arrows=False, head_len=0.0, head_half=0.0):
        ux, uy = _unit(p1[0] - p0[0], p1[1] - p0[1])
        nx, ny = -uy, ux
        a, b = list(p0), list(p1)
        polys = []
        if arrows:
            # the shaft stops inside each head so the tips stay sharp
            a = [p0[0] + ux * head_len * 0.7, p0[1] + uy * head_len * 0.7]
            b = [p1[0] - ux * head_len * 0.7, p1[1] - uy * head_len * 0.7]
            for tip, sgn in ((p0, 1), (p1, -1)):
                bx, by = tip[0] + sgn * ux * head_len, tip[1] + sgn * uy * head_len
                polys.append([tuple(tip), (bx + nx * head_half, by + ny * head_half),
                              (bx - nx * head_half, by - ny * head_half)])
        hw = width / 2.0
        polys.append([(a[0] + nx * hw, a[1] + ny * hw), (b[0] + nx * hw, b[1] + ny * hw),
                      (b[0] - nx * hw, b[1] - ny * hw), (a[0] - nx * hw, a[1] - ny * hw)])
        box, mask = self._rasterise(polys)
        el = Element("line", role, piece, text, box, mask, p0=tuple(map(float, p0)), p1=tuple(map(float, p1)),
                     arrows=arrows)
        self.elements.append(el)
        return el

    def label(self, text, centre, angle_deg, px, role, piece=0, max_w=None, max_h=None):
        """Text centred on `centre`, baseline along `angle_deg` (image coordinates, y down)."""
        big = label_text.render(text, px * SS)
        if max_w or max_h:
            scale = min((max_w * SS / big.width) if max_w else 9.0, (max_h * SS / big.height) if max_h else 9.0, 1.0)
            if scale < 1.0:
                big = big.resize((max(1, round(big.width * scale)), max(1, round(big.height * scale))),
                                 Image.Resampling.LANCZOS)
        rot = big.rotate(-angle_deg, resample=Image.Resampling.BICUBIC, expand=True)
        cx, cy = centre
        w, h = rot.width / SS, rot.height / SS
        x0 = int(math.floor(cx - w / 2)) - 1
        y0 = int(math.floor(cy - h / 2)) - 1
        W, H = int(math.ceil(w)) + 3, int(math.ceil(h)) + 3
        canvas = Image.new("L", (W * SS, H * SS), 0)
        canvas.paste(rot, (int(round((cx - w / 2 - x0) * SS)), int(round((cy - h / 2 - y0) * SS))))
        small = np.asarray(canvas.reduce(SS), np.uint8)
        # clip to the image
        sx0, sy0 = max(0, -x0), max(0, -y0)
        ex0, ey0 = max(0, x0), max(0, y0)
        ex1, ey1 = min(self.size[0], x0 + W), min(self.size[1], y0 + H)
        mask = small[sy0:sy0 + (ey1 - ey0), sx0:sx0 + (ex1 - ex0)]
        el = Element("label", role, piece, text, (ex0, ey0, ex1, ey1), mask, centre=(float(cx), float(cy)),
                     angle=float(angle_deg))
        el.clipped = (ex0, ey0, ex1, ey1) != (x0, y0, x0 + W, y0 + H)
        self.elements.append(el)
        return el

    # ---- composition ------------------------------------------------------------------------
    def alpha(self):
        a = np.zeros((self.size[1], self.size[0]), np.uint8)
        for el in self.elements:
            x0, y0, x1, y1 = el.box
            np.maximum(a[y0:y1, x0:x1], el.mask, out=a[y0:y1, x0:x1])
        return a

    def compose(self, base):
        """base: PIL RGB of self.size. Product pixels are untouched wherever the layer has no ink.
        DEMAISON_MEMORY_V5: the same float32 formula is evaluated only on the pixels that carry ink (identical
        output, ~45 MB instead of ~250 MB at 2000 px)."""
        out = np.array(base.convert("RGB"), np.uint8)
        alpha = self.alpha()
        ys, xs = np.nonzero(alpha)
        if len(ys):
            px = out[ys, xs].astype(np.float32)
            a = alpha[ys, xs].astype(np.float32)[:, None] / 255.0
            mixed = px * (1.0 - a) + np.array(INK, np.float32) * a
            out[ys, xs] = np.clip(np.round(mixed), 0, 255).astype(np.uint8)
        return Image.fromarray(out)


# --------------------------------------------------------------------------------------
# Single product: cut-out on a white canvas + dynamic placement
# --------------------------------------------------------------------------------------

SINGLE_SIZE = 2000
SINGLE_MAX_FILL = 0.66                   # longest product side, fraction of the canvas (upper bound)
SINGLE_MIN_FILL = 0.40                   # below this the layout is reported (product too small)
DEPTH_ANGLE = 35.0                       # receding breadth/depth line, degrees above horizontal


def product_mask_from_alpha(alpha, min_fraction=0.01):
    """alpha: uint8 HxW -> bool mask of the product (specks < 1% of the largest part removed)."""
    import cv2
    m = (alpha >= 128).astype(np.uint8)
    n, labels, stats, _ = cv2.connectedComponentsWithStats(m, connectivity=8)
    if n <= 1:
        return m.astype(bool)
    areas = stats[1:, cv2.CC_STAT_AREA]
    keep = np.zeros(n, bool)
    keep[1:] = areas >= max(1, min_fraction * areas.max())
    return keep[labels]


@dataclass
class SingleLayout:
    image: object                        # PIL RGB canvas with the product only
    mask: np.ndarray                     # bool product mask on the canvas
    box: tuple                           # product bbox (x0, y0, x1, y1) on the canvas
    layer: AnnotationLayer
    expected: list                       # [{"role", "text", "piece"}]
    notes: list = field(default_factory=list)


def _single_metrics(size):
    S = size
    return {"gap": 0.032 * S, "clear": 0.012 * S, "px": int(round(0.028 * S)), "line": max(2.0, 0.0016 * S),
            "head_len": 0.014 * S, "head_half": 0.0050 * S, "edge": 0.035 * S}


def _place_cutout(rgba, size, region, max_side):
    """Scale the cut-out uniformly to fit `region` (x0, y0, x1, y1) and centre it. -> (rgb canvas, alpha, box)."""
    alpha = np.asarray(rgba.getchannel("A"))
    mask = product_mask_from_alpha(alpha)
    ys, xs = np.nonzero(mask)
    if not len(xs):
        raise ValueError("no product found in the cut-out")
    bx0, bx1, by0, by1 = int(xs.min()), int(xs.max()) + 1, int(ys.min()), int(ys.max()) + 1
    bw, bh = bx1 - bx0, by1 - by0
    rw, rh = region[2] - region[0], region[3] - region[1]
    scale = min(rw / bw, rh / bh, max_side / max(bw, bh))
    nw, nh = max(1, int(round(bw * scale))), max(1, int(round(bh * scale)))
    ox = int(round(region[0] + (rw - nw) / 2))
    oy = int(round(region[1] + (rh - nh) / 2))
    crop = rgba.crop((bx0, by0, bx1, by1)).resize((nw, nh), Image.Resampling.LANCZOS)
    a = np.asarray(crop.getchannel("A"), np.float32) / 255.0
    keep = product_mask_from_alpha(np.asarray(rgba.getchannel("A"))[by0:by1, bx0:bx1])
    keep_r = np.asarray(Image.fromarray(keep.astype(np.uint8) * 255).resize((nw, nh), Image.Resampling.BILINEAR)) > 0
    a = a * keep_r                                   # drop specks that are not part of the product
    rgb = np.asarray(crop.convert("RGB"), np.float32)
    canvas = np.full((size, size, 3), 255, np.uint8)            # DEMAISON_MEMORY_V5: region-only float maths
    region = rgb * a[..., None] + 255.0 * (1.0 - a[..., None])
    canvas[oy:oy + nh, ox:ox + nw] = np.clip(np.round(region), 0, 255).astype(np.uint8)
    del region, rgb
    full_a = np.zeros((size, size), np.float32)
    full_a[oy:oy + nh, ox:ox + nw] = a
    m = full_a >= 0.5
    ys, xs = np.nonzero(m)
    box = (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1)
    return Image.fromarray(canvas), full_a, m, box


def layout_single(rgba, spec, size=SINGLE_SIZE):
    """
    rgba: PIL RGBA cut-out of ONE product (any shape); spec: [{"axis": height|width|depth|diameter, "text"}].
    -> SingleLayout. Placement is computed from the product's real outline every time - no fixed coordinates.
    """
    M = _single_metrics(size)
    roles = {row["axis"]: row["text"] for row in spec}
    if not roles:
        raise ValueError("no measurements")
    lab_h = M["px"] * 0.95                                  # rendered text height (approx.) for margins
    depth_len_guess = 0.14 * size
    # margins needed by each annotation (computed, then the product is fitted into what remains)
    right = M["edge"] + (M["gap"] + M["clear"] + lab_h if "height" in roles else 0)
    bottom = M["edge"] + (M["gap"] + M["clear"] + lab_h if "width" in roles else 0)
    top = M["edge"] + (M["gap"] + M["clear"] + lab_h if "diameter" in roles else 0)
    left = M["edge"] + (depth_len_guess * math.cos(math.radians(DEPTH_ANGLE)) + M["clear"] + lab_h
                        if "depth" in roles else 0)
    if "depth" in roles and "width" not in roles:
        bottom = max(bottom, M["edge"] + depth_len_guess * math.sin(math.radians(DEPTH_ANGLE)) * 0.2)
    # balance: keep the product near the centre even when only one side needs room
    left, right = max(left, 0.6 * right), max(right, 0.6 * left)
    top, bottom = max(top, 0.6 * bottom), max(bottom, 0.6 * top)
    notes = []
    max_side = SINGLE_MAX_FILL * size
    for attempt in range(6):
        region = (left, top, size - right, size - bottom)
        image, alpha, mask, box = _place_cutout(rgba, size, region, max_side)
        layer = AnnotationLayer((size, size))
        expected = _annotate_single(layer, box, roles, M, size)
        bad = [el for el in layer.elements if getattr(el, "clipped", False) or not _inside(el, size, M["edge"] * 0.4)]
        if not bad:
            break
        max_side *= 0.92
        left, right, top, bottom = (v + 0.01 * size for v in (left, right, top, bottom))
    longest = max(box[2] - box[0], box[3] - box[1])
    if longest < SINGLE_MIN_FILL * size:
        notes.append("the product had to be drawn small to fit every measurement")
    return SingleLayout(image=image, mask=mask, box=box, layer=layer, expected=expected, notes=notes)


def _inside(el, size, margin):
    x0, y0, x1, y1 = el.box
    ys, xs = np.nonzero(el.mask > 24)
    if not len(xs):
        return False
    return (x0 + xs.min() >= margin and y0 + ys.min() >= margin and x0 + xs.max() <= size - margin
            and y0 + ys.max() <= size - margin)


def _upright(angle):
    a = (angle + 180.0) % 360.0 - 180.0
    if a > 90:
        a -= 180
    if a <= -90:
        a += 180
    return a


def _annotate_single(layer, box, roles, M, size):
    x0, y0, x1, y1 = box
    gap, clear, px, lw = M["gap"], M["clear"], M["px"], M["line"]
    hl, hh = M["head_len"], M["head_half"]
    expected = []

    def place(role, p0, p1, outward, text_angle):
        layer.line(p0, p1, lw, role, 0, roles[role], arrows=True, head_len=hl, head_half=hh)
        mid = ((p0[0] + p1[0]) / 2, (p0[1] + p1[1]) / 2)
        probe = label_text.render(roles[role], px)
        thick = probe.height                                # text height across the line
        c = (mid[0] + outward[0] * (clear + thick / 2 + lw), mid[1] + outward[1] * (clear + thick / 2 + lw))
        layer.label(roles[role], c, text_angle, px, role, 0)
        expected.append({"role": role, "text": roles[role], "piece": 0})

    if "height" in roles:
        x = x1 + gap
        place("height", (x, y0), (x, y1), (1.0, 0.0), 90.0)           # reads top -> bottom, like the reference
    width_y = None
    if "width" in roles:
        width_y = y1 + gap
        place("width", (x0, width_y), (x1, width_y), (0.0, 1.0), 0.0)
    if "diameter" in roles:
        y = y0 - gap
        place("diameter", (x0, y), (x1, y), (0.0, -1.0), 0.0)
    if "depth" in roles:
        base_y = width_y if width_y is not None else y1 + 0.4 * gap
        corner = (x0 - 0.45 * gap, base_y)
        ref_len = (x1 - x0) if "width" in roles else (y1 - y0)
        L = min(max(0.38 * ref_len, 0.075 * size), 0.2 * size)
        a = math.radians(DEPTH_ANGLE)
        d = (-math.cos(a), -math.sin(a))                               # receding: up and to the left
        end = (corner[0] + d[0] * L, corner[1] + d[1] * L)
        outward = (-math.sin(a), math.cos(a))                          # down-left, away from the product
        place("depth", corner, end, outward, _upright(math.degrees(math.atan2(d[1], d[0]))))
    return expected


# --------------------------------------------------------------------------------------
# Multi-product sets: draw the layout plan (reference style: thin lines, no arrowheads)
# --------------------------------------------------------------------------------------

def render_plan(plan, size):
    """plan: multi_item_guides.Plan on a canvas of `size`. -> (AnnotationLayer, expected list)."""
    from backend.services import multi_item_guides as guides
    layer = AnnotationLayer((size, size))
    lw = max(2.0, 0.0017 * size)
    expected = []
    for s in plan.strokes:
        layer.line(s.p0, s.p1, lw, s.role, s.piece, s.text, arrows=False)
        box_w, box_h = s.label_size
        px = int(round(guides.LABEL_H * size * 1.05))
        layer.label(s.text, s.label_centre, s.label_angle, px, s.role, s.piece, max_w=box_w * 1.05, max_h=box_h)
        expected.append({"role": s.role, "text": s.text, "piece": s.piece})
    return layer, expected


# --------------------------------------------------------------------------------------
# Verification of the final pixels
# --------------------------------------------------------------------------------------

@dataclass
class Audit:
    status: str = "failed"               # passed | failed
    issues: list = field(default_factory=list)
    metrics: dict = field(default_factory=dict)

    @property
    def passed(self):
        return self.status == "passed"


def _masks_overlap(a, c, thr=40):
    """True when two elements share an ink pixel (> thr). Compares only the intersection of their boxes."""
    x0, y0 = max(a.box[0], c.box[0]), max(a.box[1], c.box[1])
    x1, y1 = min(a.box[2], c.box[2]), min(a.box[3], c.box[3])
    if x1 <= x0 or y1 <= y0:
        return False
    am = a.mask[y0 - a.box[1]:y1 - a.box[1], x0 - a.box[0]:x1 - a.box[0]] > thr
    cm = c.mask[y0 - c.box[1]:y1 - c.box[1], x0 - c.box[0]:x1 - c.box[0]] > thr
    return bool((am & cm).any())


def _dist_to_segment(pt, a, b):
    p, a, b = (np.asarray(v, float) for v in (pt, a, b))
    d = b - a
    t = float(np.clip(np.dot(p - a, d) / max(float(np.dot(d, d)), 1e-9), 0.0, 1.0))
    return float(np.hypot(*(p - (a + t * d))))


def _mask_points(mask, limit=4000):
    ys, xs = np.nonzero(mask)
    pts = np.stack([xs, ys], 1).astype(np.float64)
    if len(pts) > limit:
        pts = pts[:: len(pts) // limit + 1]
    return pts


def audit(base, final, layer, expected, product_masks, length_axes=None, edge=0.012, min_label_h=0.012):
    """
    base: PIL RGB canvas with products only; final: the delivered PIL RGB image; layer: AnnotationLayer used;
    expected: [{"role", "text", "piece"}]; product_masks: {piece: bool mask} (single product: {0: mask}).
    length_axes: {piece: (unit_vector, lo, hi, centre)} for coverage checks of length/width/height lines.
    """
    import cv2
    rep = Audit()
    W, H = final.size
    b = np.asarray(base.convert("RGB"))                 # DEMAISON_MEMORY_V5: uint8 (same comparisons, 1/2 memory)
    f = np.asarray(final.convert("RGB"))
    union = np.zeros((H, W), bool)
    for m in product_masks.values():
        union |= m
    lines = [e for e in layer.elements if e.kind == "line"]
    labels = [e for e in layer.elements if e.kind == "label"]
    rep.metrics.update(products=len(product_masks), lines=len(lines), labels=len(labels), expected=len(expected))

    # 1. exact element inventory: one line + one label per expected measurement, identical strings
    want = sorted((e["piece"], e["role"], e["text"]) for e in expected)
    got_lines = sorted((e.piece, e.role, e.text) for e in lines)
    got_labels = sorted((e.piece, e.role, e.text) for e in labels)
    if got_lines != want:
        rep.issues.append(f"lines do not match the entered measurements ({len(lines)} drawn, {len(want)} expected)")
    if got_labels != want:
        rep.issues.append(f"labels do not match the entered measurements ({len(labels)} drawn, {len(want)} expected)")
    if len(set(want)) != len(want):
        rep.issues.append("duplicate measurement entries")

    # 2. product pixels untouched and no ink on any product
    if not np.array_equal(f[union], b[union]):
        changed = int((f[union] != b[union]).any(axis=1).sum())
        rep.issues.append(f"{changed} product pixels were changed")
    k = max(3, int(round(0.002 * max(W, H))) | 1)
    near = cv2.dilate(union.astype(np.uint8), np.ones((k, k), np.uint8)) > 0
    ink = layer.alpha()
    if int((ink[near] > 24).sum()):
        rep.issues.append("a measurement line or label touches a product")

    # 3. nothing but the planned elements changed (no extra lines, labels, objects or debug marks)
    changed = (cv2.absdiff(f, b).max(axis=2) > 6) & (ink == 0)
    stray = int(changed.sum())
    rep.metrics["stray_pixels"] = stray
    if stray > 0:
        rep.issues.append(f"{stray} pixels outside the planned measurement graphics differ from the product canvas")

    # 4. every element fully inside the canvas, labels legible, no overlaps between elements
    margin = edge * max(W, H)
    for el in layer.elements:
        if getattr(el, "clipped", False) or not _inside(el, max(W, H), margin):
            rep.issues.append(f"the {el.role} {el.kind} for piece {el.piece} is not fully inside the image")
    for el in labels:
        ys, xs = np.nonzero(el.mask > 96)
        if len(xs) == 0:
            rep.issues.append(f'label "{el.text}" is empty')
            continue
        # thickness across the baseline = text height
        th = math.radians(el.angle)
        n = np.array([-math.sin(th), math.cos(th)])
        across = np.stack([xs, ys], 1) @ n
        if float(np.ptp(across)) < min_label_h * max(W, H):
            rep.issues.append(f'label "{el.text}" is too small to read')
    els = layer.elements
    for i in range(len(els)):
        for j in range(i + 1, len(els)):
            a, c = els[i], els[j]
            if a.kind == "line" and c.kind == "line":
                continue                                     # lines never cross by construction (checked below)
            if _masks_overlap(a, c):
                rep.issues.append(f'"{a.text}" ({a.kind}) overlaps "{c.text}" ({c.kind})')
    for i in range(len(lines)):
        for j in range(i + 1, len(lines)):
            if _masks_overlap(lines[i], lines[j]):
                rep.issues.append(f'the lines "{lines[i].text}" and "{lines[j].text}" cross')

    # 5. association: label -> nearest line is its own; line -> nearest product is its own
    for lab in labels:
        dists = [(_dist_to_segment(lab.centre, ln.p0, ln.p1), ln) for ln in lines]
        if dists:
            own = min(dists, key=lambda t: t[0])[1]
            if (own.piece, own.role, own.text) != (lab.piece, lab.role, lab.text):
                rep.issues.append(f'label "{lab.text}" sits closer to another measurement line than to its own')
    if len(product_masks) > 1:
        pts = {p: _mask_points(m, 1500) for p, m in product_masks.items()}
        for ln in lines:
            samples = [np.asarray(ln.p0, float) + t * (np.asarray(ln.p1, float) - np.asarray(ln.p0, float))
                       for t in (0.25, 0.5, 0.75)]
            score = {p: min(float(np.min(np.hypot(*(q - s).T))) for s in samples) for p, q in pts.items() if len(q)}
            nearest = min(score, key=score.get)
            if nearest != ln.piece:
                rep.issues.append(f'the "{ln.text}" line of piece {ln.piece} is closer to piece {nearest}')

    # 6. coverage of the measured extent
    for ln in lines:
        axis = (length_axes or {}).get((ln.piece, ln.role))
        if axis is None:
            continue
        u, lo, hi = axis
        t0, t1 = sorted((float(np.dot(ln.p0, u)), float(np.dot(ln.p1, u))))
        span = max(hi - lo, 1.0)
        cover = max(0.0, min(t1, hi) - max(t0, lo)) / span
        over = max(0.0, lo - t0) + max(0.0, t1 - hi)
        rep.metrics[f"cover_{ln.piece}_{ln.role}"] = round(cover, 3)
        if cover < 0.97 or over > 0.04 * span:
            rep.issues.append(f'the {ln.role} line "{ln.text}" does not span the product exactly '
                              f"(covers {cover:.0%})")

    rep.status = "failed" if rep.issues else "passed"
    return rep


def extent(mask, u):
    """Product extent along the unit vector u: (lo, hi)."""
    pts = _mask_points(mask, 20000)
    proj = pts @ np.asarray(u, float)
    return float(proj.min()), float(proj.max()) + 1.0
