# DEMAISON_PRODUCT_PROTECTION_V4
"""
Original-product protection for Infographic and Lifestyle images ("product plate" architecture).

THE PROBLEM (real paid outputs, V3)
    Gemini re-draws the products it is shown: a 4-piece utensil set came back with 5 utensils, the serving fork
    became a spoon, the flat serving spoon became round - even with strong prompts.

THE ARCHITECTURE
    1. Cut the real products out of the seller's photo locally (rembg; plain light backgrounds also work without
       it) and number the pieces (exact count, touching pieces split only when the seller's item count confirms it).
    2. Build a LAYOUT PLATE at Gemini's output size: the original product pixels arranged for the chosen design
       (rotations / translations only - never resized per piece, never redrawn) inside the composition's hero zone,
       plus genuine DETAIL CROPS cut from the original photo in the composition's detail frames. Everything else is
       a flat neutral placeholder.
    3. ONE Gemini request designs the page / scene AROUND the plate (background, surface, light, shadows,
       typography) and is told to leave every product and detail crop in place.
    4. FREE local post-processing: find where Gemini left the plate (scale + shift search), check every piece,
       then paste the ORIGINAL product and detail-crop pixels back at that position (mild colour harmonisation only,
       never geometry). Gemini's shadows and scene stay. Then look for any extra product Gemini may have added
       elsewhere (template search of every piece). If Gemini moved or replaced the products so the plate cannot be
       found, NOTHING is pasted (that would create duplicates) and the image is flagged - never silently passed.

    If the products cannot be cut out locally, the previous Gemini-only behaviour is used and the response says so.
    Disable with DEMAISON_PRODUCT_PROTECTION=0.
"""

import math
import os
import re
from dataclasses import dataclass, field
from io import BytesIO

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageOps

PLATE_SIZE = 1024
PLACEHOLDER = (226, 223, 217)
ALIGN_MIN = 0.55            # NCC of the protected region needed to accept Gemini's placement
PIECE_REDRAWN = 0.45        # per-piece NCC below this = Gemini re-drew that piece (it is replaced by the original)
DUPLICATE_SCORE = 0.70      # masked edge correlation of a piece template elsewhere in the image = extra product


def enabled():
    return os.getenv("DEMAISON_PRODUCT_PROTECTION", "1").strip() != "0"


# --------------------------------------------------------------------------------------
# 1. Products
# --------------------------------------------------------------------------------------

@dataclass
class Piece:
    rgba: Image.Image                  # tight RGBA cut-out (source resolution)
    box: tuple                         # (x0, y0, x1, y1) in the source photo
    angle: float = 0.0                 # long-axis direction, degrees (image coords)
    elongated: bool = False
    head_sign: int = 1                 # +1: the wider end lies in +axis direction


@dataclass
class Products:
    source: Image.Image                # RGB photo (thumbnail)
    rgba: Image.Image                  # whole cut-out
    pieces: list                       # Piece, left -> right (only when the count is confirmed)
    count: int
    confident: bool
    method: str
    notes: list = field(default_factory=list)

    @property
    def group(self):
        """True when the pieces may be rearranged individually."""
        return self.confident and len(self.pieces) == self.count and self.count >= 1


def _piece_axis(mask):
    ys, xs = np.nonzero(mask)
    pts = np.stack([xs, ys], 1).astype(np.float64)
    c = pts.mean(0)
    cov = np.cov((pts - c).T)
    vals, vecs = np.linalg.eigh(cov)
    u = vecs[:, 1]
    proj = (pts - c) @ u
    nrm = (pts - c) @ np.array([-u[1], u[0]])
    lo, hi = proj.min(), proj.max()
    span = max(hi - lo, 1.0)
    w_lo = np.ptp(nrm[proj < lo + 0.3 * span]) if (proj < lo + 0.3 * span).any() else 0
    w_hi = np.ptp(nrm[proj > hi - 0.3 * span]) if (proj > hi - 0.3 * span).any() else 0
    elong = math.sqrt(max(vals[1], 1e-9) / max(vals[0], 1e-9))
    return math.degrees(math.atan2(u[1], u[0])), (1 if w_hi >= w_lo else -1), elong >= 2.2


def load_products(image_bytes, segmenter=None, stated_count=0, count_result=None):
    """-> Products. Raises RuntimeError when no local cut-out is possible."""
    from backend.services import dimension_local as dl
    from backend.services import multi_item_dimensions as mid
    with Image.open(BytesIO(image_bytes)) as src:
        image = ImageOps.exif_transpose(src).convert("RGB")
    image.thumbnail((1600, 1600), Image.Resampling.LANCZOS)
    rgba, method = dl.cutout(image, segmenter)
    alpha = np.asarray(rgba.getchannel("A"))
    pieces_raw, _, _ = mid.detect_pieces(rgba)
    split = False
    if stated_count and len(pieces_raw) < stated_count:
        pieces_raw, split = mid.split_touching(pieces_raw, int(stated_count))
    confident = bool(count_result.confident) if count_result is not None else False
    count = int(count_result.count) if count_result is not None and count_result.count else len(pieces_raw)
    if stated_count and len(pieces_raw) == int(stated_count):
        confident, count = True, int(stated_count)
    notes = []
    if split:
        notes.append("touching products were separated along their contact line")
    if count != len(pieces_raw):
        confident = False
    pieces = []
    union = np.zeros(alpha.shape, bool)
    for p in pieces_raw:
        union |= p.mask
    k = max(3, int(round(0.003 * max(alpha.shape))) | 1)
    for p in sorted(pieces_raw, key=lambda q: q.centroid[0]):
        own = cv2.dilate(p.mask.astype(np.uint8), np.ones((k, k), np.uint8)) > 0
        own &= ~(union & ~p.mask)
        a = np.maximum(alpha * own, p.mask * 255).astype(np.uint8)
        ys, xs = np.nonzero(a > 8)
        box = (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1)
        arr = np.dstack([np.asarray(image), a])[box[1]:box[3], box[0]:box[2]]
        ang, head, elong = _piece_axis(p.mask)
        pieces.append(Piece(Image.fromarray(arr, "RGBA"), box, ang, elong, head))
    return Products(image, rgba, pieces, count, confident, method, notes)


# --------------------------------------------------------------------------------------
# 2. Arrangements (pixel-preserving: rotation + translation, one common scale)
# --------------------------------------------------------------------------------------

ARRANGEMENT_KINDS = {
    "elongated_set": ["diagonal", "fan", "upright_row", "cascade"],
    "set": ["original", "height_row", "original"],
}


def arrangement_kind(recipe, products):
    if recipe is None or not products.group or products.count < 2:
        return "original"
    opts = ARRANGEMENT_KINDS.get(recipe.get("shape_class"), [])
    if not opts:
        return "original"
    return opts[int(recipe.get("index", 0)) % len(opts)]


def _rotate_piece(piece, target_deg, head_down=True):
    """Rotate so the long axis points along target_deg (from vertical, clockwise) with the head end down."""
    # current direction of the head end in image coords
    head_dir = piece.angle if piece.head_sign > 0 else piece.angle + 180.0
    want = 90.0 - target_deg if head_down else -90.0 - target_deg   # 90 = pointing down in image coords
    turn = want - head_dir
    return piece.rgba.rotate(-turn, resample=Image.Resampling.BICUBIC, expand=True)


def _alpha(img):
    return np.asarray(img.getchannel("A")) > 64


def _pack(images, direction, gap):
    """Place images one after another along `direction` so their alpha masks keep at least `gap` px apart."""
    dx, dy = direction
    placed = []                                    # (img, x, y)
    occ = None
    for img in images:
        m = _alpha(img).astype(np.uint8)
        if gap > 0:
            m = cv2.dilate(m, np.ones((2 * gap + 1, 2 * gap + 1), np.uint8))
        if not placed:
            placed.append((img, 0, 0))
            occ = [(m > 0, 0, 0)]
            continue
        px, py = placed[-1][1], placed[-1][2]
        t = 0.0
        while True:
            x, y = int(round(px + dx * t)), int(round(py + dy * t))
            hit = False
            for om, ox, oy in occ:
                x0, y0 = max(x, ox), max(y, oy)
                x1, y1 = min(x + m.shape[1], ox + om.shape[1]), min(y + m.shape[0], oy + om.shape[0])
                if x1 > x0 and y1 > y0:
                    if (m[y0 - y:y1 - y, x0 - x:x1 - x].astype(bool) & om[y0 - oy:y1 - oy, x0 - ox:x1 - ox]).any():
                        hit = True
                        break
            if not hit:
                break
            t += 6.0
        placed.append((img, x, y))
        occ.append((m > 0, x, y))
    return placed


def _flatten(placed):
    """-> (RGBA group image, [bool mask per piece in group coordinates])."""
    x0 = min(x for _, x, _ in placed)
    y0 = min(y for _, _, y in placed)
    x1 = max(x + im.width for im, x, _ in placed)
    y1 = max(y + im.height for im, _, y in placed)
    out = Image.new("RGBA", (x1 - x0, y1 - y0), (0, 0, 0, 0))
    masks = []
    for im, x, y in placed:
        out.alpha_composite(im, (x - x0, y - y0))
        m = np.zeros((y1 - y0, x1 - x0), bool)
        m[y - y0:y - y0 + im.height, x - x0:x - x0 + im.width] = np.asarray(im.getchannel("A")) > 128
        masks.append(m)
    return out, masks


def arrange(products, kind):
    """-> (RGBA group image at source scale, [bool mask per piece]). Uncertain count: ONE untouched group."""
    if not products.group or not products.pieces:
        a = np.asarray(products.rgba.getchannel("A"))
        ys, xs = np.nonzero(a > 8)
        crop = products.rgba.crop((int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1))
        return crop, [np.asarray(crop.getchannel("A")) > 128]
    if kind == "original":
        return _flatten([(p.rgba, p.box[0], p.box[1]) for p in products.pieces])
    longest = max(max(p.rgba.size) for p in products.pieces)
    gap = max(4, int(0.05 * longest))
    pieces = products.pieces
    if kind == "height_row":
        imgs = [p.rgba for p in sorted(pieces, key=lambda p: p.rgba.height)]
        placed = _pack(imgs, (1, 0), gap)
        base = max(im.height for im in imgs)
        placed = [(im, x, base - im.height) for im, x, _ in placed]      # bottoms aligned
        return _flatten(placed)
    if kind == "upright_row":
        imgs = [_rotate_piece(p, 0) for p in pieces]
        placed = _pack(imgs, (1, 0), gap)
        base = max(im.height for im in imgs)
        return _flatten([(im, x, base - im.height) for im, x, _ in placed])
    if kind == "diagonal":
        # heads down-left, handles up-right (like a classic flat-lay); stacked across the pieces' axis
        imgs = [_rotate_piece(p, -40) for p in pieces]
        a = math.radians(40)
        return _flatten(_pack(imgs, (math.cos(a), math.sin(a)), gap))
    if kind == "cascade":
        imgs = [_rotate_piece(p, -28) for p in pieces]
        return _flatten(_pack(imgs, (0.95, -0.30), gap))
    if kind == "fan":
        n = len(pieces)
        angles = np.linspace(-28, 28, n) if n > 1 else [0]
        imgs = [_rotate_piece(p, -a, head_down=False) for p, a in zip(pieces, angles)]
        return _flatten(_pack(imgs, (1, 0), gap))
    return arrange(products, "original")


# --------------------------------------------------------------------------------------
# 3. Detail crops from the original photo
# --------------------------------------------------------------------------------------

_COUNT_WORDS = {"zero": 0, "one": 1, "two": 2, "three": 3, "two or three": 3}


def detail_count(layout, products):
    d = layout.get("details") or {}
    if not d.get("zone"):
        return 0
    n = _COUNT_WORDS.get(str(d.get("count", "")).strip().lower(), 0)
    if products.count >= 4:
        n = min(n, 2)
    return n


def _slot_aspect(shape):
    s = str(shape or "").lower()
    if "landscape" in s:
        return 1.5
    if s == "rectangle":
        return 0.8
    return 1.0


def detail_slots(layout, n, size=PLATE_SIZE):
    """Boxes (px) for n detail frames inside the composition's detail zone, leaving room for headings."""
    d = layout.get("details") or {}
    if not n or not d.get("zone"):
        return []
    l, t, r, b = (v * size for v in d["zone"])
    w, h = r - l, b - t
    aspect = _slot_aspect(d.get("shape"))
    heading_room = 0.30 if layout.get("text", {}).get("zone") == d["zone"] else 0.06
    slots = []
    if h > 1.3 * w:                                     # column
        band = h / n
        sh = band * (1 - heading_room)
        sw = min(w * 0.88, sh * aspect)
        sh = sw / aspect
        for i in range(n):
            cx, top = l + w / 2, t + i * band + band * 0.04
            slots.append((cx - sw / 2, top, cx + sw / 2, top + sh))
    else:                                               # row (or a single frame)
        band = w / n
        sw = band * 0.92
        sh = min(h * (1 - heading_room) * 0.96, sw / aspect)
        sw = sh * aspect
        for i in range(n):
            cx = l + band * (i + 0.5)
            cy = t + (h * (1 - heading_room)) / 2
            slots.append((cx - sw / 2, cy - sh / 2, cx + sw / 2, cy + sh / 2))
    return [tuple(int(round(v)) for v in s) for s in slots]


def choose_details(products, n, aspect=1.0):
    """Pick n distinctive, non-overlapping windows on the real products (different pieces first)."""
    if n <= 0:
        return []
    gray = np.asarray(products.source.convert("L"), np.float32)
    gx, gy = cv2.Sobel(gray, cv2.CV_32F, 1, 0), cv2.Sobel(gray, cv2.CV_32F, 0, 1)
    energy = np.hypot(gx, gy)
    alpha = np.asarray(products.rgba.getchannel("A")) > 128
    regions = [p.box for p in products.pieces] or [tuple(map(int, Image.fromarray(alpha.astype(np.uint8)).getbbox()))]
    cands = []
    for idx, (x0, y0, x1, y1) in enumerate(regions):
        side = max(60, int(0.30 * max(x1 - x0, y1 - y0)))
        ww, hh = int(side * math.sqrt(aspect)), int(side / math.sqrt(aspect))
        step = max(8, side // 5)
        for y in range(y0, max(y0 + 1, y1 - hh // 2), step):
            for x in range(x0, max(x0 + 1, x1 - ww // 2), step):
                X0, Y0 = max(0, x - ww // 4), max(0, y - hh // 4)
                X1, Y1 = min(alpha.shape[1], X0 + ww), min(alpha.shape[0], Y0 + hh)
                cov = alpha[Y0:Y1, X0:X1].mean() if Y1 > Y0 and X1 > X0 else 0
                if cov < 0.35:
                    continue
                e = float(energy[Y0:Y1, X0:X1][alpha[Y0:Y1, X0:X1]].mean())
                cands.append((e * min(cov, 0.75), idx, (X0, Y0, X1, Y1)))
    cands.sort(key=lambda c: -c[0])
    chosen, used = [], set()
    for rnd in (0, 1):
        for score, idx, box in cands:
            if len(chosen) >= n:
                break
            if rnd == 0 and idx in used:
                continue
            if any(_overlap(box, c) > 0.2 for c in chosen):
                continue
            chosen.append(box)
            used.add(idx)
    return chosen[:n]


def _overlap(a, b):
    x0, y0, x1, y1 = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
    inter = max(0, x1 - x0) * max(0, y1 - y0)
    return inter / max(1, min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1])))


def _frame_mask(shape, w, h):
    m = Image.new("L", (w, h), 0)
    dr = ImageDraw.Draw(m)
    s = str(shape or "").lower()
    if "circle" in s:
        dr.ellipse((0, 0, w - 1, h - 1), fill=255)
    elif "round" in s or "panel" in s or "tile" in s and "square corners" not in s:
        dr.rounded_rectangle((0, 0, w - 1, h - 1), radius=int(0.06 * min(w, h)), fill=255)
    else:
        dr.rectangle((0, 0, w - 1, h - 1), fill=255)
    return m


# --------------------------------------------------------------------------------------
# 4. Plate
# --------------------------------------------------------------------------------------

@dataclass
class Plate:
    image: Image.Image                 # RGB plate sent to Gemini
    layer: Image.Image                 # RGBA: products + detail crops (what is restored)
    product_alpha: np.ndarray          # float 0..1 products only
    piece_masks: list                  # bool masks of each placed piece (plate px) (group mode: one mask)
    detail_boxes: list
    count: int
    kind: str
    size: int = PLATE_SIZE
    notes: list = field(default_factory=list)


def _fit(img, box, anchor="centre", fill=0.94):
    l, t, r, b = box
    bw, bh = (r - l) * fill, (b - t) * fill
    s = min(bw / img.width, bh / img.height)
    w, h = max(1, int(round(img.width * s))), max(1, int(round(img.height * s)))
    x = int(round(l + ((r - l) - w) / 2))
    y = int(round(t + ((b - t) - h) / 2)) if anchor == "centre" else int(round(b - (b - t) * (1 - fill) / 2 - h))
    return img.resize((w, h), Image.Resampling.LANCZOS), x, y, s


def build_plate(products, hero_zone, kind="original", layout=None, size=PLATE_SIZE, anchor="centre", fill=0.94):
    """hero_zone: (l, t, r, b) fractions. layout: the infographic composition (details) or None (lifestyle)."""
    group, group_masks = arrange(products, kind)
    tight = Image.fromarray((np.asarray(group.getchannel("A")) > 64).astype(np.uint8) * 255).getbbox()
    if tight:                                   # faint shadow / rotation padding must not shrink the products
        group = group.crop(tight)
        group_masks = [m[tight[1]:tight[3], tight[0]:tight[2]] for m in group_masks]
    box = tuple(v * size for v in hero_zone)
    img, x, y, s = _fit(group, box, anchor, fill)
    layer = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    layer.alpha_composite(img, (x, y))
    product_alpha = np.asarray(layer.getchannel("A"), np.float32) / 255.0
    piece_masks = []
    for gm in group_masks:
        small = np.asarray(Image.fromarray(gm.astype(np.uint8) * 255).resize(img.size, Image.Resampling.NEAREST)) > 0
        full = np.zeros((size, size), bool)
        full[y:y + img.height, x:x + img.width] = small[:size - y, :size - x]
        piece_masks.append(full)
    notes = []
    details = []
    if layout is not None:
        nd = detail_count(layout, products)
        slots = detail_slots(layout, nd, size)
        aspect = _slot_aspect((layout.get("details") or {}).get("shape"))
        windows = choose_details(products, len(slots), aspect)
        for slot, win in zip(slots, windows):
            w, h = slot[2] - slot[0], slot[3] - slot[1]
            crop = products.source.crop(win).resize((w, h), Image.Resampling.LANCZOS).convert("RGBA")
            crop.putalpha(_frame_mask((layout.get("details") or {}).get("shape"), w, h))
            layer.alpha_composite(crop, (slot[0], slot[1]))
            details.append(slot)
        if len(windows) < len(slots):
            notes.append(f"only {len(windows)} genuine detail crop(s) could be taken from the photo")
    plate = Image.new("RGB", (size, size), PLACEHOLDER)
    plate.paste(layer, (0, 0), layer)
    return Plate(plate, layer, product_alpha, piece_masks, details, products.count, kind, size, notes)


def plate_jpeg(plate):
    buf = BytesIO()
    plate.image.save(buf, "JPEG", quality=95, subsampling=0)
    return buf.getvalue()


# --------------------------------------------------------------------------------------
# 5. Prompt blocks
# --------------------------------------------------------------------------------------

def infographic_block(plate):
    n, d = plate.count, len(plate.detail_boxes)
    words = {1: "ONE", 2: "TWO", 3: "THREE", 4: "FOUR", 5: "FIVE", 6: "SIX", 7: "SEVEN", 8: "EIGHT"}
    count = words.get(n, str(n))
    det = (f" and {d} genuine detail crop(s) cut from the same photograph, already in their frames" if d else "")
    return f"""PROTECTED PRODUCT PLATE (highest priority - overrides any other instruction about the products)
The attached image is the LAYOUT PLATE for this design. It already contains the seller's real product photograph cut-outs - exactly {count} product(s){det} - placed where this composition needs them. The flat light-grey area is an empty placeholder for your design.
- Keep every product EXACTLY where it is in the plate: same position, size, angle, outline, colours and details. Do not move, resize, rotate, redraw, restyle, re-shape, mirror, merge, duplicate, remove or replace any product. A fork stays that fork, a flat spoon stays that flat spoon.
- The finished image contains exactly {count} complete product(s): the ones already placed. Never draw another product, utensil, copy, reflection-copy or look-alike anywhere - not in the background, not in a frame, not as a prop.
- Keep each detail crop exactly inside its frame; you may give the frames a thin border, soft shadow or caption below. Do not draw any other detail image.
- Replace ONLY the grey placeholder: build the page / scene of the blueprint around the products, add natural contact shadows under them, and put the title and feature headings in the text zones. Never place text, shapes or decorations over a product or a detail crop.
- The product arrangement is final: ignore any other arrangement instruction."""


def lifestyle_block(plate):
    n = plate.count
    return f"""PROTECTED PRODUCT PLATE (highest priority - overrides any other instruction about the product)
The attached image already contains the seller's real product photograph cut-out ({n} product(s)) placed where the final photograph needs it. The flat light-grey area is an empty placeholder.
- Keep every product EXACTLY where it is: same position, size, angle, outline, colours, finish and details. Do not move, resize, rotate, redraw, re-shape, duplicate, remove or replace any product, and do not cover it with props, food, hands or text.
- Build the realistic lifestyle setting AROUND the products: a real surface under them seen from the same camera angle as the products, natural light that matches their highlights, soft contact shadows and reflections where they touch the surface, and a tasteful, product-appropriate environment.
- The finished photograph contains exactly {n} of these products and no other copy or look-alike of them anywhere."""


# --------------------------------------------------------------------------------------
# 6. Restoration and checks
# --------------------------------------------------------------------------------------

@dataclass
class Protection:
    status: str = "unavailable"        # restored | failed | unavailable
    issues: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    metrics: dict = field(default_factory=dict)
    image: Image.Image = None

    def header(self):
        return self.status + (";" + ",".join(sorted(set(self.metrics.get("flags", [])))) if self.metrics.get("flags") else "")


def _gray(img, size):
    return np.asarray(img.convert("L").resize((size, size), Image.Resampling.BILINEAR), np.float32)


def _ncc(a, b):
    a = a - a.mean()
    b = b - b.mean()
    d = math.sqrt(float((a * a).sum()) * float((b * b).sum()))
    return float((a * b).sum()) / d if d > 1e-6 else 0.0


def _matrix(s, dx, dy, size):
    c = size / 2.0
    return np.array([[s, 0, c - s * c + dx], [0, s, c - s * c + dy]], np.float32)


def locate(plate, output, work=256, prot_full=None):
    """-> (score, s, dx, dy) mapping plate px -> output px (both at plate size). Searches scale and shift."""
    out = output.convert("RGB").resize((plate.size, plate.size), Image.Resampling.LANCZOS)
    P = _gray(plate.image, work)
    O = _gray(out, work)
    if prot_full is None:
        prot_full = np.asarray(plate.layer.getchannel("A")) > 128
    prot = np.asarray(Image.fromarray(prot_full.astype(np.uint8) * 255)
                      .resize((work, work), Image.Resampling.NEAREST)) > 0
    if prot.sum() < 50:
        return 0.0, 1.0, 0.0, 0.0
    best = (-1.0, 1.0, 0.0, 0.0)
    k = work / plate.size
    pv = P[prot]
    for s in (0.94, 0.96, 0.98, 1.0, 1.02, 1.04, 1.06):
        for dy in range(-14, 15, 2):
            for dx in range(-14, 15, 2):
                M = _matrix(s, dx, dy, work)
                Wd = cv2.warpAffine(O, cv2.invertAffineTransform(M), (work, work), flags=cv2.INTER_LINEAR,
                                    borderMode=cv2.BORDER_REPLICATE)
                sc = _ncc(pv, Wd[prot])
                if sc > best[0]:
                    best = (sc, s, dx, dy)
    sc, s, dx, dy = best
    # refine shifts at 1 px around the best
    for ddy in (-1, 0, 1):
        for ddx in (-1, 0, 1):
            M = _matrix(s, dx + ddx, dy + ddy, work)
            Wd = cv2.warpAffine(O, cv2.invertAffineTransform(M), (work, work), flags=cv2.INTER_LINEAR,
                                borderMode=cv2.BORDER_REPLICATE)
            v = _ncc(pv, Wd[prot])
            if v > sc:
                sc, best = v, (v, s, dx + ddx, dy + ddy)
    sc, s, dx, dy = best[0], best[1], best[2] / k, best[3] / k
    return _refine(plate, out, prot_full=prot_full, start=(sc, s, dx, dy))


def _refine(plate, out, prot_full, start, radius=6):
    """Full-resolution refinement (1 px, 0.5 % scale) inside the protected bounding box."""
    P = np.asarray(plate.image.convert("L"), np.float32)
    O = np.asarray(out.convert("L"), np.float32)
    ys, xs = np.nonzero(prot_full)
    if not len(xs):
        return start
    pv = P[prot_full]
    sc0, s0, dx0, dy0 = start
    size = plate.size

    def score(s, dx, dy):
        M = _matrix(s, dx, dy, size)
        Wd = cv2.warpAffine(O, cv2.invertAffineTransform(M), (size, size), flags=cv2.INTER_LINEAR,
                            borderMode=cv2.BORDER_REPLICATE)
        return _ncc(pv, Wd[prot_full])

    best = (score(s0, dx0, dy0), s0, dx0, dy0)
    for dy in range(-radius, radius + 1, 2):
        for dx in range(-radius, radius + 1, 2):
            v = score(s0, dx0 + dx, dy0 + dy)
            if v > best[0]:
                best = (v, s0, dx0 + dx, dy0 + dy)
    for _ in range(4):                                   # alternate scale and shift until nothing improves
        before = best
        for ds in (-0.02, -0.01, -0.005, 0.005, 0.01, 0.02):
            v = score(best[1] + ds, best[2], best[3])
            if v > best[0]:
                best = (v, best[1] + ds, best[2], best[3])
        for dy in (-2, -1, 0, 1, 2):
            for dx in (-2, -1, 0, 1, 2):
                v = score(best[1], best[2] + dx, best[3] + dy)
                if v > best[0]:
                    best = (v, best[1], best[2] + dx, best[3] + dy)
        if best == before:
            break
    return best


def _piece_scores(plate, out_sq, s, dx, dy):
    M = _matrix(s, dx, dy, plate.size)
    O = np.asarray(out_sq.convert("L"), np.float32)
    Wd = cv2.warpAffine(O, cv2.invertAffineTransform(M), (plate.size, plate.size), flags=cv2.INTER_LINEAR,
                        borderMode=cv2.BORDER_REPLICATE)
    P = np.asarray(plate.image.convert("L"), np.float32)
    return [_ncc(P[m], Wd[m]) if m.sum() > 30 else 1.0 for m in plate.piece_masks]


def restore(plate, output_bytes, harmonise=0.08, check_duplicates=True):
    """-> Protection with the final PIL image (original pixels restored) or the untouched output on failure."""
    rep = Protection()
    with Image.open(BytesIO(output_bytes)) as im:
        out = ImageOps.exif_transpose(im).convert("RGB")
    W, H = out.size
    score, s, dx, dy = locate(plate, out)
    rep.metrics.update(align=round(score, 3), scale=s, shift=(round(dx, 1), round(dy, 1)))
    if score < ALIGN_MIN:
        rep.status = "failed"
        rep.issues.append("Gemini moved or redrew the products, so the original products could not be restored; "
                          "this image may not show the exact original products")
        rep.metrics["flags"] = ["not_aligned"]
        rep.image = out
        return rep
    # Robust re-alignment: a piece Gemini re-drew must not pull the transform; refine on the pieces it kept.
    out_sq = out.resize((plate.size, plate.size), Image.Resampling.LANCZOS) if (W, H) != (plate.size,) * 2 else out
    scores = _piece_scores(plate, out_sq, s, dx, dy)
    good = [m for m, v in zip(plate.piece_masks, scores) if v >= PIECE_REDRAWN]
    if good and len(good) < len(plate.piece_masks):
        keep = np.zeros((plate.size, plate.size), bool)
        for m in good:
            keep |= m
        for box in plate.detail_boxes:
            keep[box[1]:box[3], box[0]:box[2]] = True
        score, s, dx, dy = locate(plate, out_sq, prot_full=keep)
        rep.metrics.update(align=round(score, 3), scale=s, shift=(round(dx, 1), round(dy, 1)), realigned=True)
    # transform plate px -> output px
    kx, ky = W / plate.size, H / plate.size
    M = _matrix(s, dx, dy, plate.size)
    M = np.array([[M[0, 0] * kx, 0, M[0, 2] * kx], [0, M[1, 1] * ky, M[1, 2] * ky]], np.float32)
    layer = np.asarray(plate.layer, np.float32)
    warped = cv2.warpAffine(layer, M, (W, H), flags=cv2.INTER_LINEAR, borderValue=(0, 0, 0, 0))
    a = warped[..., 3:4] / 255.0
    rgb = warped[..., :3]
    o = np.asarray(out, np.float32)
    # per-piece identity check BEFORE restoring (did Gemini keep or redraw each piece?)
    flags = []
    pa = cv2.warpAffine(plate.product_alpha, M, (W, H), flags=cv2.INTER_LINEAR)
    redrawn = 0
    for i, m in enumerate(plate.piece_masks, 1):
        mw = cv2.warpAffine(m.astype(np.float32), M, (W, H), flags=cv2.INTER_NEAREST) > 0.5
        if mw.sum() < 30:
            continue
        g_out = o[mw].mean(axis=1)
        g_org = rgb[mw].mean(axis=1)
        v = _ncc(g_out, g_org)
        rep.metrics[f"piece_{i}"] = round(v, 3)
        if v < PIECE_REDRAWN:
            redrawn += 1
    if redrawn:
        flags.append("redrawn_piece_replaced")
        rep.warnings.append(f"Gemini re-drew {redrawn} product(s); the original product pixels were put back - "
                            "check the edges around them")
    # mild colour harmonisation of the original pixels toward Gemini's lighting (gain only, never geometry)
    prod = pa > 0.5
    if harmonise and prod.sum() > 100:
        gain = (o[prod].mean(0) + 1.0) / (rgb[prod].mean(0) + 1.0)
        gain = np.clip(gain, 1 - harmonise, 1 + harmonise)
        rgb = np.where((pa > 0.01)[..., None], rgb * gain, rgb)
        rep.metrics["gain"] = [round(float(g), 3) for g in gain]
    final = o * (1 - a) + rgb * a
    final_img = Image.fromarray(np.clip(np.round(final), 0, 255).astype(np.uint8))
    rep.image = final_img
    rep.status = "restored"
    if check_duplicates:
        dups = find_duplicates(plate, final_img, M)
        rep.metrics["duplicate_score"] = round(dups[0], 3) if dups else 0.0
        if dups and dups[0] >= DUPLICATE_SCORE:
            flags.append("possible_extra_product")
            rep.issues.append("a shape very similar to one of the products appears outside the product area - "
                              "check for an extra product")
            rep.status = "failed"
    rep.metrics["flags"] = flags
    return rep


def _edges(gray):
    g = cv2.GaussianBlur(gray, (3, 3), 0)
    return np.hypot(cv2.Sobel(g, cv2.CV_32F, 1, 0), cv2.Sobel(g, cv2.CV_32F, 0, 1))


def find_duplicates(plate, final_img, M, work=384, colour_tol=0.10):
    """
    Search for every placed piece OUTSIDE the protected area at scales 0.6-1.4: masked normalised correlation of
    the grey image, then the colours under the template must match the piece's own colours (wood grain or other
    striped backgrounds correlate with thin shapes but not with their colours).
    -> [best score, (x, y)] of colour-consistent matches, or []. Heuristic: flags likely extra products of the
    same orientation; it cannot prove their absence.
    """
    W, H = final_img.size
    k = work / max(W, H)
    small = final_img.convert("RGB").resize((int(W * k), int(H * k)), Image.Resampling.BILINEAR)
    rgb = np.asarray(small, np.float32)
    img = np.asarray(small.convert("L"), np.float32)
    warped_layer = cv2.warpAffine(np.asarray(plate.layer, np.float32), M, (W, H), flags=cv2.INTER_LINEAR)
    prot = cv2.resize((warped_layer[..., 3] > 20).astype(np.uint8), (img.shape[1], img.shape[0]),
                      interpolation=cv2.INTER_NEAREST)
    prot = cv2.dilate(prot, np.ones((9, 9), np.uint8)) > 0
    Gz = img.copy()
    Gz[prot] = float(np.median(img))                    # the restored products themselves never match
    layer_rgb = np.asarray(plate.layer.convert("RGB"), np.float32)
    layer_l = np.asarray(plate.layer.convert("L"), np.float32)
    best = []
    for m in plate.piece_masks:
        ys, xs = np.nonzero(m)
        if not len(xs):
            continue
        x0, y0, x1, y1 = xs.min(), ys.min(), xs.max() + 1, ys.max() + 1
        piece = layer_l[y0:y1, x0:x1]
        piece_rgb = layer_rgb[y0:y1, x0:x1]
        mask = m[y0:y1, x0:x1].astype(np.uint8)
        for sc in (0.6, 0.8, 1.0, 1.2, 1.4):
            f = k * sc * (W / plate.size)
            tw, th = max(8, int((x1 - x0) * f)), max(8, int((y1 - y0) * f))
            if tw >= Gz.shape[1] or th >= Gz.shape[0]:
                continue
            t = cv2.resize(piece, (tw, th), interpolation=cv2.INTER_AREA)
            tm = cv2.resize(mask, (tw, th), interpolation=cv2.INTER_NEAREST)
            if tm.sum() < 20 or t[tm > 0].std() < 1e-3:
                continue
            t_rgb = cv2.resize(piece_rgb, (tw, th), interpolation=cv2.INTER_AREA)[tm > 0]
            t_mean, t_std = t_rgb.mean(0), t_rgb.std(0)
            r = cv2.matchTemplate(Gz, t, cv2.TM_CCOEFF_NORMED, mask=tm.astype(np.float32))
            r = np.nan_to_num(r, nan=0.0, posinf=0.0, neginf=0.0)
            for _ in range(6):                           # strongest peaks, each checked for colour
                _, mx, _, loc = cv2.minMaxLoc(r)
                if mx < DUPLICATE_SCORE * 0.9:
                    break
                x, y = loc
                r[max(0, y - th // 2):y + th // 2 + 1, max(0, x - tw // 2):x + tw // 2 + 1] = 0.0
                win = prot[y:y + th, x:x + tw]
                if win.size and win.mean() > 0.3:
                    continue
                w_rgb = rgb[y:y + th, x:x + tw][tm > 0]
                cdist = (np.abs(w_rgb.mean(0) - t_mean).mean() + 0.5 * np.abs(w_rgb.std(0) - t_std).mean()) / 255.0
                if cdist > colour_tol:
                    continue
                if not best or mx > best[0]:
                    best = [float(mx), loc]
                break
    return best
