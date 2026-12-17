# DEMAISON_MULTI_ITEM_DIMENSIONS_V1
"""
Multi-item dimension images (e.g. a 4- or 5-piece cutlery set) - fully local, ZERO Gemini calls.

WHY LOCAL
---------
The client's photo is the source of truth for item count, shape, appearance and arrangement, and
the client's typed numbers are the only source of measurements. So this module never regenerates
the product and never lets an AI draw numbers:

  1. parse_items_json()   validate the client's per-item measurements (name, length, width,
                          optional height/depth, per-item unit). Nothing is estimated or filled in.
  2. detect_pieces()      cut the product out of the photo (rembg, same model the white-background
                          flow already uses) and find each separate physical piece (OpenCV).
  3. order_pieces()       deterministic numbering of the pieces (left->right along the arrangement,
                          or top->bottom for vertical arrangements).
  4. map_items()          item i -> piece i by entry order, or by the client's explicit "piece"
                          numbers (manual mapping, see build_piece_preview()). Ambiguity -> error.
  5. layout + render      dimension lines, end ticks and labels placed by a collision-checked search
                          (never over an item or another label). If the lines cannot be placed
                          cleanly the image falls back to numbered badges + a measurement table.

SAFETY RULES (all enforced in code, covered by tests)
-----------------------------------------------------
  * Label numbers are the client's typed values only. Pixels are never converted to centimetres.
  * Piece count in the photo must equal the number of items entered, otherwise a clear 422-style
    error (MultiItemError) is raised. Touching / overlapping items are merged into one piece by
    detection, so they end up in this same error. Nothing is guessed.
  * If the arrangement's order is not clear (no dominant axis, or two pieces level with each other)
    and the client gave no explicit piece numbers, an error asks for manual mapping.
  * The drawn length of a dimension line follows the visible extent of the item, so lines sit
    exactly on the right piece. The height/depth tick is a fixed-size marker, not a scaled length.

This module has no FastAPI dependency; studio_generator.py converts MultiItemError to HTTP 422.
"""

import json
import math
import re
from dataclasses import dataclass, field
from io import BytesIO

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps

CANVAS = 2000
MIN_ITEMS = 2
MAX_ITEMS = 8
UNITS = ("cm", "mm", "in")

INK = (28, 28, 28)
BADGE_FILL = (28, 28, 28)
LINE_PX = 4
TICK_PX = 30
HD_BAR_PX = 70            # fixed-size height/depth marker (NOT a scaled length)
FONT_PX = 38
FONT_PX_SMALL = 34
GAP_PX = 10               # keep-out margin around items and placed elements
EDGE_PX = 40              # keep-out ring at the canvas edge
OCC_SCALE = 0.5           # collision grid resolution relative to CANVAS
NOISE_FRACTION = 0.01     # components below 1% of the largest piece are noise
MAX_UPSCALE = 2.5
OFFSETS = (34, 60, 90, 130, 180, 250, 340, 450)


class MultiItemError(ValueError):
    """Client-facing validation problem (HTTP 422). `code` is machine readable."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


# --------------------------------------------------------------------------------------
# 1. Input validation
# --------------------------------------------------------------------------------------

_NUMBER = re.compile(r"^\d+(?:\.\d+)?$")


def _clean_text(value, limit):
    text = re.sub(r"[\x00-\x1f\x7f]", " ", str(value or ""))
    return re.sub(r"\s+", " ", text).strip()[:limit]


@dataclass
class Measure:
    value: float
    text: str          # normalised number (comma->dot, no padding zeros) - kept for compatibility
    typed: str = ""    # DEMAISON_DIMENSION_LOCAL_V4: the digits exactly as typed (comma->dot); printed on the image


@dataclass
class Item:
    name: str
    unit: str
    length: Measure
    width: Measure
    height: "Measure | None" = None
    depth: "Measure | None" = None
    piece: "int | None" = None      # explicit 1-based piece number (manual mapping)


def _measure(value, field_name, item_name, required):
    blank = value is None or (isinstance(value, str) and not value.strip())
    if blank:
        if required:
            raise MultiItemError(
                "missing_measurement",
                f'Enter the {field_name} of "{item_name}". Measurements are never estimated from the photo.')
        return None
    if isinstance(value, bool):
        raise MultiItemError("invalid_measurement", f'"{item_name}": {field_name} must be a positive number.')
    raw = str(value).strip().replace(",", ".")
    if not _NUMBER.match(raw):
        raise MultiItemError(
            "invalid_measurement", f'"{item_name}": {field_name} must be a positive number (got "{raw[:20]}").')
    number = float(raw)
    if not (0.001 <= number <= 100000):
        raise MultiItemError("invalid_measurement", f'"{item_name}": {field_name} is out of range.')
    typed = raw if isinstance(value, str) else ""
    return Measure(number, f"{number:.6f}".rstrip("0").rstrip("."), typed)


def parse_items_json(raw):
    """
    -> (items, preview_only)

    Accepts a JSON list of item objects, or {"items": [...], "preview": true}. A preview request
    needs no measurements (it only numbers the detected pieces).
    """
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        raise MultiItemError("invalid_items_json", "The item measurements could not be read (invalid JSON).")
    preview = False
    rows = data
    if isinstance(data, dict):
        preview = bool(data.get("preview"))
        rows = data.get("items")
        if preview:
            return [], True
    if not isinstance(rows, list):
        raise MultiItemError("invalid_items_json", "Item measurements must be a list of items.")
    if len(rows) < MIN_ITEMS:
        raise MultiItemError(
            "too_few_items",
            "Multi-item mode needs at least 2 items. For a single product use the standard Dimensions fields.")
    if len(rows) > MAX_ITEMS:
        raise MultiItemError("too_many_items", f"Multi-item mode supports up to {MAX_ITEMS} items.")

    items, seen = [], set()
    for number, row in enumerate(rows, 1):
        if not isinstance(row, dict):
            raise MultiItemError("invalid_items_json", f"Item {number} is not valid.")
        name = _clean_text(row.get("name"), 40)
        if not name:
            raise MultiItemError("missing_name", f"Enter a name for item {number}; it is used to match measurements to pieces.")
        if name.casefold() in seen:
            raise MultiItemError(
                "duplicate_name", f'Two items are named "{name}". Give every item a unique name so no measurement can be mixed up.')
        seen.add(name.casefold())
        unit = _clean_text(row.get("unit") or "cm", 6).lower()
        if unit not in UNITS:
            raise MultiItemError("invalid_unit", f'"{name}": unit must be one of {", ".join(UNITS)}.')
        piece = row.get("piece")
        if piece in ("", None):
            piece = None
        else:
            try:
                piece = int(str(piece).strip())
            except ValueError:
                raise MultiItemError("invalid_piece", f'"{name}": Piece # must be a whole number.')
        items.append(Item(
            name=name, unit=unit,
            length=_measure(row.get("length"), "length", name, True),
            width=_measure(row.get("width"), "width", name, True),
            height=_measure(row.get("height"), "height", name, False),
            depth=_measure(row.get("depth"), "depth", name, False),
            piece=piece,
        ))

    given = [i.piece for i in items if i.piece is not None]
    if given:
        if len(given) != len(items):
            raise MultiItemError(
                "partial_piece_mapping", "Either enter a Piece # for every item or for none of them.")
        if sorted(given) != list(range(1, len(items) + 1)):
            raise MultiItemError(
                "invalid_piece", f"Piece numbers must be each of 1 to {len(items)} exactly once.")
    return items, False


# --------------------------------------------------------------------------------------
# 2. Segmentation and piece detection
# --------------------------------------------------------------------------------------

class LowMemoryCutoutUnavailable(ValueError):
    """Neither local cut-out method found a usable product in low-memory mode."""


def light_cutout(image):
    """DEMAISON_MEMORY_V5: lightweight cut-out for photos on a plain light background (no model, no download)."""
    from backend.services.dimension_local import light_background, threshold_cutout
    if not light_background(image):
        raise LowMemoryCutoutUnavailable("photo background is not plain and light")
    return threshold_cutout(image)


def low_memory_cutout(image):
    try:
        return light_cutout(image)
    except LowMemoryCutoutUnavailable:
        from backend.services import compact_cutout

        try:
            return compact_cutout.cutout(image)
        except ValueError as exc:
            raise LowMemoryCutoutUnavailable("no reliable product foreground") from exc


def default_segmenter(image):
    """Use local cut-out methods appropriate for the server's memory budget."""
    from backend.services import memory_guard
    if memory_guard.low_memory_mode():
        return low_memory_cutout(image)
    try:
        import colorama.win32
        colorama.win32.winapi_test = lambda: False
    except Exception:
        pass
    from rembg import remove
    from backend.services import white_background as wb

    buffer = BytesIO()
    image.convert("RGB").save(buffer, format="PNG")
    with wb._lock:
        out = remove(buffer.getvalue(), session=wb._get_session())
    return Image.open(BytesIO(out)).convert("RGBA")


@dataclass
class Piece:
    mask: np.ndarray                 # bool, source resolution
    area: int
    centroid: tuple                  # (x, y) source px
    hull: np.ndarray                 # (k, 2) float32, source px
    number: int = 0                  # 1-based, assigned by order_pieces()


def detect_pieces(rgba):
    """-> (pieces in arbitrary order, alpha array, kept union mask). Raises when nothing is found."""
    alpha = np.asarray(rgba.getchannel("A"))
    mask = (alpha >= 128).astype(np.uint8)
    height, width = mask.shape
    k = max(3, int(round(0.004 * max(height, width))) | 1)
    closed = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((k, k), np.uint8))
    count, labels, stats, _ = cv2.connectedComponentsWithStats(closed, connectivity=8)
    comps = [(i, int(stats[i, cv2.CC_STAT_AREA])) for i in range(1, count)]
    if not comps:
        raise MultiItemError("no_items_detected", "No product was detected in the photo. Use a clear, well-lit product photo.")
    biggest = max(a for _, a in comps)
    pieces = []
    for i, area in comps:
        if area < NOISE_FRACTION * biggest:
            continue
        m = labels == i
        pts = cv2.findNonZero(m.astype(np.uint8))
        hull = cv2.convexHull(pts).reshape(-1, 2).astype(np.float32)
        if len(hull) < 3:
            continue
        ys, xs = np.nonzero(m)
        pieces.append(Piece(mask=m, area=area, centroid=(float(xs.mean()), float(ys.mean())), hull=hull))
    if not pieces:
        raise MultiItemError("no_items_detected", "No product was detected in the photo.")
    kept = np.zeros_like(mask, dtype=bool)
    for p in pieces:
        kept |= p.mask
    kept = cv2.dilate(kept.astype(np.uint8), np.ones((k, k), np.uint8)) > 0
    return pieces, alpha, kept


# DEMAISON_TOUCHING_SPLIT_V4
def split_touching(pieces, target, max_rounds=6):
    """
    The seller entered `target` items but fewer separate shapes were found because some products touch in the
    photo. Split the touching shapes along their narrowest contact (distance-transform watershed) - only when
    that produces EXACTLY `target` plausible pieces; otherwise the original detection is returned unchanged.
    -> (pieces, split_happened). Never invents a piece: every pixel of the result belongs to a detected shape.
    """
    if target <= len(pieces) or target - len(pieces) > 3:
        return pieces, False
    try:
        from skimage.segmentation import watershed
    except Exception:
        return pieces, False
    work = list(pieces)
    for _ in range(max_rounds):
        if len(work) >= target:
            break
        best = None
        for idx, p in enumerate(sorted(work, key=lambda q: -q.area)):
            m = p.mask.astype(np.uint8)
            dist = cv2.distanceTransform(m, cv2.DIST_L2, 5)
            peak = float(dist.max())
            for frac in (0.25, 0.32, 0.40, 0.50, 0.60):
                cores = (dist > frac * peak).astype(np.uint8)
                n, lab, st, _ = cv2.connectedComponentsWithStats(cores, connectivity=8)
                big = [i for i in range(1, n) if st[i, cv2.CC_STAT_AREA] >= 0.04 * st[1:, cv2.CC_STAT_AREA].max()]
                if len(big) < 2:
                    continue
                big = sorted(big, key=lambda i: -st[i, cv2.CC_STAT_AREA])[:2]
                markers = np.zeros(m.shape, np.int32)
                for k, i in enumerate(big, 1):
                    markers[lab == i] = k
                parts = watershed(-dist, markers, mask=m.astype(bool))
                for k in (1, 2):                         # loose fragments belong to the other part
                    nk, lk, sk, _ = cv2.connectedComponentsWithStats((parts == k).astype(np.uint8), connectivity=8)
                    if nk > 2:
                        keep = 1 + int(np.argmax(sk[1:, cv2.CC_STAT_AREA]))
                        parts[(lk > 0) & (lk != keep)] = 3 - k
                areas = [int((parts == k).sum()) for k in (1, 2)]
                if min(areas) < 0.15 * max(areas):
                    continue
                # contact width must be small compared with the parts (a real touching point, not a body)
                contact = cv2.dilate((parts == 1).astype(np.uint8), np.ones((3, 3), np.uint8)) & (parts == 2)
                if int(contact.sum()) > 0.6 * np.sqrt(min(areas)):
                    continue
                # each part must look like a whole product, not a fragment (e.g. a spoon cut at its neck):
                # compared with the other detected pieces, or with each other when nothing else was found
                dims = []
                for k in (1, 2):
                    pts = cv2.findNonZero((parts == k).astype(np.uint8))
                    (_, _), (rw, rh), _ = cv2.minAreaRect(pts)
                    dims.append((areas[k - 1], max(rw, rh)))
                others = [q for q in work if q is not p]
                if others:
                    o_dims = []
                    for q in others:
                        (_, _), (rw, rh), _ = cv2.minAreaRect(cv2.findNonZero(q.mask.astype(np.uint8)))
                        o_dims.append((q.area, max(rw, rh)))
                    min_area, min_long = min(d[0] for d in o_dims), min(d[1] for d in o_dims)
                    if any(a < 0.5 * min_area or lng < 0.6 * min_long for a, lng in dims):
                        continue
                else:
                    (a1, l1), (a2, l2) = dims
                    if max(l1, l2) > 1.6 * min(l1, l2) or max(a1, a2) > 2.5 * min(a1, a2):
                        continue
                best = (p, parts)
                break
            if best:
                break
        if best is None:
            return pieces, False
        p, parts = best
        work = [q for q in work if q is not p]
        for k in (1, 2):
            mk = parts == k
            ys, xs = np.nonzero(mk)
            pts = cv2.findNonZero(mk.astype(np.uint8))
            hull = cv2.convexHull(pts).reshape(-1, 2).astype(np.float32)
            work.append(Piece(mask=mk, area=int(mk.sum()), centroid=(float(xs.mean()), float(ys.mean())), hull=hull))
    if len(work) != target:
        return pieces, False
    return work, True


def order_pieces(pieces):
    """
    Number the pieces 1..N deterministically along the arrangement. Returns (ordered, ambiguity)
    where ambiguity is "" or a short reason; ordering is always returned so that explicit
    "piece" numbers (shown by the preview) map consistently.
    """
    n = len(pieces)
    if n == 1:
        pieces[0].number = 1
        return list(pieces), ""
    c = np.array([p.centroid for p in pieces], dtype=np.float64)
    centred = c - c.mean(axis=0)
    values, vectors = np.linalg.eigh(centred.T @ centred / n)
    d = vectors[:, 1]
    ratio = values[1] / max(values[0], 1e-9)
    if abs(d[0]) >= 0.35:
        if d[0] < 0:
            d = -d                        # left -> right
    elif d[1] < 0:
        d = -d                            # top -> bottom for vertical arrangements
    proj = centred @ d
    order = np.argsort(proj, kind="stable")
    span = float(proj.max() - proj.min())
    min_gap = float(np.diff(proj[order]).min()) if n > 1 else span
    reason = ""
    if ratio < 2.0:
        reason = "the items are not laid out along one clear line"
    elif span <= 0 or min_gap < 0.04 * span:
        reason = "two items are level with each other"
    ordered = [pieces[i] for i in order]
    for number, p in enumerate(ordered, 1):
        p.number = number
    return ordered, reason


# --------------------------------------------------------------------------------------
# 3. Drawing helpers
# --------------------------------------------------------------------------------------

_FONT_FILES = {
    False: [r"C:\Windows\Fonts\segoeui.ttf", r"C:\Windows\Fonts\arial.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/dejavu/DejaVuSans.ttf"],
    True: [r"C:\Windows\Fonts\segoeuib.ttf", r"C:\Windows\Fonts\arialbd.ttf",
           "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf"],
}


def _font(size, bold=False):
    for path in _FONT_FILES[bool(bold)]:
        try:
            return ImageFont.truetype(path, size)
        except Exception:
            continue
    try:
        return ImageFont.load_default(size)
    except TypeError:
        return ImageFont.load_default()


def _text_block(lines, size, bold_first=False):
    """Transparent RGBA image holding centred text lines -> (image, width, height)."""
    pad = 8
    fonts = [_font(size, bold_first and i == 0) for i in range(len(lines))]
    widths = [f.getlength(t) for f, t in zip(fonts, lines)]
    line_h = int(size * 1.3)
    w = int(math.ceil(max(widths))) + 2 * pad
    h = line_h * len(lines) + 2 * pad - int(size * 0.1)
    img = Image.new("RGBA", (w, h), (255, 255, 255, 0))
    dr = ImageDraw.Draw(img)
    for i, (f, t, tw) in enumerate(zip(fonts, lines, widths)):
        dr.text(((w - tw) / 2, pad + i * line_h), t, font=f, fill=INK + (255,))
    return img, w, h


def _upright(theta_deg):
    while theta_deg > 90:
        theta_deg -= 180
    while theta_deg <= -90:
        theta_deg += 180
    return theta_deg


def _rect_poly(cx, cy, w, h, theta_deg):
    t = math.radians(theta_deg)
    c, s = math.cos(t), math.sin(t)
    out = []
    for lx, ly in ((-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)):
        out.append((cx + lx * c - ly * s, cy + lx * s + ly * c))
    return out


def _circle_poly(center, radius, sides=28):
    return [(center[0] + radius * math.cos(2 * math.pi * i / sides),
             center[1] + radius * math.sin(2 * math.pi * i / sides)) for i in range(sides)]


def _raster(prims, n, scale, grow=0):
    m = np.zeros((n, n), np.uint8)
    for p in prims:
        if p[0] == "line":
            _, a, b, t = p
            cv2.line(m, (int(round(a[0] * scale)), int(round(a[1] * scale))),
                     (int(round(b[0] * scale)), int(round(b[1] * scale))), 255,
                     max(1, int(round((t + 2 * grow) * scale))))
        else:
            pts = np.round(np.array(p[1], dtype=np.float64) * scale).astype(np.int32)
            cv2.fillPoly(m, [pts], 255)
            if grow > 0:
                cv2.polylines(m, [pts], True, 255, max(1, int(round(2 * grow * scale))))
    return m > 0


class _Occupancy:
    """Collision grid: items (with margin), the canvas edge ring and everything already placed."""

    def __init__(self, piece_masks):
        self.scale = OCC_SCALE
        self.n = int(CANVAS * self.scale)
        grid = np.zeros((self.n, self.n), bool)
        k = max(1, int(round(2 * GAP_PX * self.scale)) | 1)
        for m in piece_masks:
            small = cv2.resize(m.astype(np.uint8), (self.n, self.n), interpolation=cv2.INTER_AREA) > 0
            grid |= cv2.dilate(small.astype(np.uint8), np.ones((k, k), np.uint8)) > 0
        edge = int(EDGE_PX * self.scale)
        grid[:edge, :] = grid[-edge:, :] = True
        grid[:, :edge] = grid[:, -edge:] = True
        self.grid = grid
        # distance of every grid cell to each piece, for the "belongs to its own item" rule
        self.dist = []
        for m in piece_masks:
            small = cv2.resize(m.astype(np.uint8), (self.n, self.n), interpolation=cv2.INTER_AREA) > 0
            self.dist.append(cv2.distanceTransform((~small).astype(np.uint8), cv2.DIST_L2, 3))

    def owned_by(self, owner, points):
        """True when every canvas point is strictly closer to piece `owner` than to any other piece."""
        if len(self.dist) < 2:
            return True
        for x, y in points:
            ix = min(max(int(x * self.scale), 0), self.n - 1)
            iy = min(max(int(y * self.scale), 0), self.n - 1)
            own = self.dist[owner][iy, ix]
            if any(d[iy, ix] <= own for j, d in enumerate(self.dist) if j != owner):
                return False
        return True

    def hits(self, prims):
        return bool((_raster(prims, self.n, self.scale) & self.grid).any())

    def commit(self, prims):
        self.grid |= _raster(prims, self.n, self.scale, grow=GAP_PX)


# --------------------------------------------------------------------------------------
# 4. Geometry and layout
# --------------------------------------------------------------------------------------

@dataclass
class _Geo:
    u: np.ndarray
    v: np.ndarray
    u0: float
    u1: float
    v0: float
    v1: float
    head: int          # +1: wide end is at u1, -1: wide end is at u0
    aspect: float

    def P(self, u, v):
        return self.u * u + self.v * v

    @property
    def length_px(self):
        return self.u1 - self.u0

    @property
    def width_px(self):
        return self.v1 - self.v0


def _geometry(mask_canvas):
    pts = cv2.findNonZero(mask_canvas.astype(np.uint8))
    hull = cv2.convexHull(pts).reshape(-1, 2).astype(np.float32)
    box = cv2.boxPoints(cv2.minAreaRect(hull))
    e0, e1 = box[1] - box[0], box[2] - box[1]
    u = e0 if np.linalg.norm(e0) >= np.linalg.norm(e1) else e1
    u = (u / np.linalg.norm(u)).astype(np.float64)
    if u[0] < -1e-6 or (abs(u[0]) <= 1e-6 and u[1] < 0):
        u = -u
    v = np.array([-u[1], u[0]])
    ys, xs = np.nonzero(mask_canvas)
    pix = np.column_stack((xs, ys)).astype(np.float64)
    pu, pv = pix @ u, pix @ v
    u0, u1, v0, v1 = float(pu.min()), float(pu.max()), float(pv.min()), float(pv.max())
    span = max(u1 - u0, 1.0)
    low = pv[pu <= u0 + 0.25 * span]
    high = pv[pu >= u1 - 0.25 * span]
    spread_lo = float(low.max() - low.min()) if len(low) else 0.0
    spread_hi = float(high.max() - high.min()) if len(high) else 0.0
    return _Geo(u, v, u0, u1, v0, v1, 1 if spread_hi >= spread_lo else -1, (u1 - u0) / max(v1 - v0, 1.0))


@dataclass
class _Element:
    kind: str                  # "length" | "width" | "hd" | "badge"
    item: str
    prims: list
    label_poly: list
    label_img: object = None
    label_xy: tuple = (0, 0)
    label_angle: float = 0.0
    text: str = ""


class _LayoutFailed(Exception):
    pass


def _label_candidates(mid, normal, direction, block_w, block_h, line_len):
    """Centres to try for a label next to a line (outside first, then inside, then shifted)."""
    gap = block_h / 2 + TICK_PX / 2 + 8        # clear of the end ticks as well as the line
    out = []
    for shift in (0.0, 0.25, -0.25):
        for side in (1, -1):
            out.append(mid + normal * side * gap + direction * shift * max(line_len, block_w))
    return out


def _try_dimension_line(occ, owner, a, b, tick_dir, lines, size, bold_first, label_normal, label_dir_deg):
    """
    Try to commit one dimension line a-b with end ticks and a label. Returns an _Element or None.
    `tick_dir` is the unit vector for the end ticks, `label_normal` the unit normal of the line.
    """
    prims_line = [("line", a, b, LINE_PX)]
    for end in (a, b):
        t0 = (end[0] - tick_dir[0] * TICK_PX / 2, end[1] - tick_dir[1] * TICK_PX / 2)
        t1 = (end[0] + tick_dir[0] * TICK_PX / 2, end[1] + tick_dir[1] * TICK_PX / 2)
        prims_line.append(("line", t0, t1, LINE_PX))
    if occ.hits(prims_line):
        return None
    mid_point = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
    if not occ.owned_by(owner, [mid_point]):
        return None                      # the line would sit nearer to a neighbouring item
    img, w, h = _text_block(lines, size, bold_first)
    theta = _upright(label_dir_deg)
    mid = (np.array(a) + np.array(b)) / 2
    direction = (np.array(b) - np.array(a))
    length = float(np.linalg.norm(direction))
    direction = direction / max(length, 1e-9)
    own = _raster(prims_line, occ.n, occ.scale)
    for centre in _label_candidates(mid, np.array(label_normal), direction, w, h, length):
        poly = _rect_poly(centre[0], centre[1], w, h, theta)
        prims_label = [("poly", poly)]
        lab = _raster(prims_label, occ.n, occ.scale)
        if (lab & occ.grid).any() or (lab & own).any():
            continue
        if not occ.owned_by(owner, [(centre[0], centre[1])]):
            continue                      # label would read as belonging to a neighbouring item
        return _Element("dim", "", prims_line + prims_label, poly, img, (float(centre[0]), float(centre[1])), theta)
    return None


def _layout_inline(items_geo, masks, compact):
    """items_geo: [(Item, _Geo)] in item order. Returns [_Element]. Raises _LayoutFailed."""
    occ = _Occupancy(masks)
    elements = []
    size = FONT_PX if not compact else FONT_PX_SMALL
    for owner, (item, g) in enumerate(items_geo):
        u_deg = math.degrees(math.atan2(g.u[1], g.u[0]))
        v_deg = math.degrees(math.atan2(g.v[1], g.v[0]))
        placed = {}
        # ---- length: parallel to the long axis, beside the item
        lines = [f"L {item.length.text} {item.unit}"] if compact else [item.name, f"L {item.length.text} {item.unit}"]
        for d in OFFSETS:
            for side in (1, -1):
                vpos = g.v1 + d if side == 1 else g.v0 - d
                a, b = g.P(g.u0, vpos), g.P(g.u1, vpos)
                el = _try_dimension_line(occ, owner, a, b, g.v, lines, size, not compact, g.v * side, u_deg)
                if el:
                    el.kind, el.item, el.text = "length", item.name, " / ".join(lines)
                    placed["length"] = el
                    break
            if "length" in placed:
                break
        if "length" not in placed:
            raise _LayoutFailed(f"length:{item.name}")
        occ.commit(placed["length"].prims)
        elements.append(placed["length"])

        # ---- width: across the item at its wide end (then the other end)
        text = [f"W {item.width.text} {item.unit}"]
        for end in (g.head, -g.head):
            for d in OFFSETS:
                upos = g.u1 + d if end == 1 else g.u0 - d
                a, b = g.P(upos, g.v0), g.P(upos, g.v1)
                el = _try_dimension_line(occ, owner, a, b, g.u, text, size, False, g.u * end, v_deg)
                if el:
                    el.kind, el.item, el.text = "width", item.name, text[0]
                    placed["width"] = el
                    break
            if "width" in placed:
                break
        if "width" not in placed:
            raise _LayoutFailed(f"width:{item.name}")
        occ.commit(placed["width"].prims)
        elements.append(placed["width"])

        # ---- optional height / depth: fixed-size marker at the opposite end
        hd = []
        if item.height:
            hd.append(f"H {item.height.text} {item.unit}")
        if item.depth:
            hd.append(f"D {item.depth.text} {item.unit}")
        if hd:
            vc = (g.v0 + g.v1) / 2
            for end in (-g.head, g.head):
                for d in OFFSETS:
                    upos = g.u1 + d if end == 1 else g.u0 - d
                    a, b = g.P(upos, vc - HD_BAR_PX / 2), g.P(upos, vc + HD_BAR_PX / 2)
                    el = _try_dimension_line(occ, owner, a, b, g.u, hd, size, False, g.u * end, v_deg)
                    if el:
                        el.kind, el.item, el.text = "hd", item.name, " / ".join(hd)
                        placed["hd"] = el
                        break
                if "hd" in placed:
                    break
            if "hd" not in placed:
                raise _LayoutFailed(f"height/depth:{item.name}")
            occ.commit(placed["hd"].prims)
            elements.append(placed["hd"])
    return elements


def _pole(mask):
    dist = cv2.distanceTransform(mask.astype(np.uint8), cv2.DIST_L2, 5)
    y, x = np.unravel_index(int(dist.argmax()), dist.shape)
    return float(x), float(y)


def _layout_badges(numbered_masks, centroids, radius=28):
    """Numbered badges next to (or, as a last resort, on) each piece. -> (elements, on_item_numbers)."""
    occ = _Occupancy([m for _, m in numbered_masks])
    centre_all = np.mean(np.array(centroids), axis=0)
    elements, on_item = [], []
    for number, mask in numbered_masks:
        ys, xs = np.nonzero(mask)
        cen = np.array([xs.mean(), ys.mean()])
        outward = cen - centre_all
        norm = np.linalg.norm(outward)
        outward = outward / norm if norm > 1e-6 else np.array([0.0, -1.0])
        angles = sorted((2 * math.pi * i / 24 for i in range(24)),
                        key=lambda a: -(math.cos(a) * outward[0] + math.sin(a) * outward[1]))
        chosen = None
        for ang in angles:
            dvec = np.array([math.cos(ang), math.sin(ang)])
            exit_pt = cen.copy()
            for _ in range(1200):
                exit_pt = exit_pt + dvec * 4
                x, y = int(exit_pt[0]), int(exit_pt[1])
                if not (0 <= x < CANVAS and 0 <= y < CANVAS) or not mask[y, x]:
                    break
            for dist in (radius + 14, radius + 50, radius + 100, radius + 170):
                centre = exit_pt + dvec * dist
                # The leader is drawn from the item edge, but collision-tested only from just
                # outside the item's own keep-out margin (which it necessarily starts inside).
                probe = [("poly", _circle_poly(centre, radius)),
                         ("line", tuple(exit_pt + dvec * (GAP_PX + 3)), tuple(centre - dvec * radius), 3)]
                if not occ.hits(probe):
                    chosen = (centre, [("poly", _circle_poly(centre, radius)),
                                       ("line", tuple(exit_pt - dvec * 2), tuple(centre - dvec * radius), 3)])
                    break
            if chosen:
                break
        if not chosen:
            centre = np.array(_pole(mask))
            prims = [("poly", _circle_poly(centre, radius))]
            chosen = (centre, prims)
            on_item.append(number)
        occ.commit(chosen[1])
        el = _Element("badge", str(number), chosen[1], _circle_poly(chosen[0], radius))
        el.label_xy, el.text = (float(chosen[0][0]), float(chosen[0][1])), str(number)
        elements.append(el)
    return elements, on_item


# --------------------------------------------------------------------------------------
# 5. Rendering
# --------------------------------------------------------------------------------------

@dataclass
class Result:
    image: Image.Image
    mode: str                                  # inline | inline-compact | table
    warnings: list = field(default_factory=list)
    mapping: list = field(default_factory=list)   # [{"item", "piece", "centroid"}]
    elements: list = field(default_factory=list)
    piece_masks: list = field(default_factory=list)   # canvas masks in piece-number order
    badge_on_item: list = field(default_factory=list)


def _place_product(rgba, alpha_keep, pieces, region):
    """Scale + centre the kept cut-out inside region=(x0,y0,x1,y1). -> (rgb canvas, canvas masks, transform)."""
    ys, xs = np.nonzero(alpha_keep)
    bx0, by0, bx1, by1 = int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1
    bw, bh = bx1 - bx0, by1 - by0
    rx0, ry0, rx1, ry1 = region
    s = min((rx1 - rx0) / bw, (ry1 - ry0) / bh, MAX_UPSCALE)
    nw, nh = max(1, int(round(bw * s))), max(1, int(round(bh * s)))
    ox, oy = int(rx0 + ((rx1 - rx0) - nw) / 2), int(ry0 + ((ry1 - ry0) - nh) / 2)

    cut = rgba.copy()
    a = np.asarray(cut.getchannel("A")).astype(np.float32) * alpha_keep
    cut.putalpha(Image.fromarray(a.astype(np.uint8)))
    flat = Image.new("RGB", cut.size, (255, 255, 255))
    flat.paste(cut, mask=cut.getchannel("A"))
    flat = flat.crop((bx0, by0, bx1, by1)).resize((nw, nh), Image.Resampling.LANCZOS)
    canvas = Image.new("RGB", (CANVAS, CANVAS), (255, 255, 255))
    canvas.paste(flat, (ox, oy))

    masks = []
    for p in pieces:
        crop = (p.mask[by0:by1, bx0:bx1].astype(np.uint8) * 255)
        res = cv2.resize(crop, (nw, nh), interpolation=cv2.INTER_LINEAR) > 127
        full = np.zeros((CANVAS, CANVAS), bool)
        full[oy:oy + nh, ox:ox + nw] = res
        masks.append(full)
    return canvas, masks


def _draw_elements(canvas, elements):
    arr = np.array(canvas)
    for el in elements:
        for prim in el.prims:
            if prim[0] == "line":
                _, a, b, t = prim
                cv2.line(arr, (int(round(a[0])), int(round(a[1]))), (int(round(b[0])), int(round(b[1]))),
                         INK, t, cv2.LINE_AA)
    out = Image.fromarray(arr)
    for el in elements:
        if el.label_img is not None:
            rot = el.label_img.rotate(-el.label_angle, expand=True, resample=Image.Resampling.BICUBIC)
            out.paste(rot, (int(round(el.label_xy[0] - rot.width / 2)), int(round(el.label_xy[1] - rot.height / 2))), rot)
    return out


def _draw_badges(canvas, elements):
    arr = np.array(canvas)
    for el in elements:
        cx, cy = el.label_xy
        cv2.circle(arr, (int(round(cx)), int(round(cy))), 28, BADGE_FILL, -1, cv2.LINE_AA)
        for prim in el.prims:
            if prim[0] == "line":
                _, a, b, t = prim
                cv2.line(arr, (int(round(a[0])), int(round(a[1]))), (int(round(b[0])), int(round(b[1]))),
                         BADGE_FILL, t, cv2.LINE_AA)
    out = Image.fromarray(arr)
    dr = ImageDraw.Draw(out)
    font = _font(34, True)
    for el in elements:
        dr.text(el.label_xy, el.text, font=font, fill=(255, 255, 255), anchor="mm")
    return out


def _fit_text(draw_font_size, text, max_width, bold=False):
    size = draw_font_size
    while size > 24:
        f = _font(size, bold)
        if f.getlength(text) <= max_width:
            return f, text
        size -= 2
    f = _font(24, bold)
    while len(text) > 3 and f.getlength(text + "...") > max_width:
        text = text[:-1]
    return f, text + "..."


def _draw_table(canvas, items, top):
    dr = ImageDraw.Draw(canvas)
    cols = [150, 250, 880, 1190, 1500, 1860]
    heads = ["#", "Item", "Length", "Width", "Height / Depth"]
    row_h = 62
    y = top
    dr.line((cols[0], y - 8, cols[-1], y - 8), fill=(190, 190, 190), width=2)
    for c, text in enumerate(heads):
        dr.text((cols[c], y + row_h / 2), text, font=_font(32, True), fill=INK, anchor="lm")
    y += row_h
    for number, item in enumerate(items, 1):
        dr.line((cols[0], y - 4, cols[-1], y - 4), fill=(225, 225, 225), width=2)
        cells = [str(number), item.name, f"{item.length.text} {item.unit}", f"{item.width.text} {item.unit}"]
        hd = []
        if item.height:
            hd.append(f"H {item.height.text} {item.unit}")
        if item.depth:
            hd.append(f"D {item.depth.text} {item.unit}")
        cells.append(", ".join(hd) if hd else "-")
        for c, text in enumerate(cells):
            f, shown = _fit_text(36, text, cols[c + 1] - cols[c] - 24, bold=(c == 0))
            dr.text((cols[c], y + row_h / 2), shown, font=f, fill=INK, anchor="lm")
        y += row_h
    dr.line((cols[0], y - 4, cols[-1], y - 4), fill=(190, 190, 190), width=2)
    return canvas


def build_multi_item_dimension_image(image, items, segmenter=None):
    """
    image: PIL RGB (<=2000px). items: parsed Items. -> Result. Raises MultiItemError on any
    ambiguity (count mismatch, unclear order, wrong axis).
    """
    rgba = (segmenter or default_segmenter)(image)
    pieces, _alpha, kept = detect_pieces(rgba)
    if len(pieces) != len(items):
        raise MultiItemError(
            "item_count_mismatch",
            f"The photo shows {len(pieces)} separate piece(s) but you entered {len(items)} item(s). "
            "Items that touch or overlap in the photo are detected as one piece. Use a photo where every item "
            "is separate, or correct the item list. 'Preview piece numbers' shows what was detected.")
    ordered, reason = order_pieces(pieces)
    manual = items[0].piece is not None
    if reason and not manual:
        raise MultiItemError(
            "item_order_ambiguous",
            f"The order of the pieces in the photo cannot be matched automatically ({reason}). "
            "Click 'Preview piece numbers' and enter a Piece # for each item so no measurement is assigned to the wrong item.")
    if manual:
        by_piece = {it.piece: it for it in items}
        mapped = [(by_piece[p.number], p) for p in ordered]
    else:
        mapped = list(zip(items, ordered))
    items_by_piece = [it for it, _ in mapped]          # in piece-number order

    # ---- axis sanity (geometry only, no centimetres from pixels)
    alpha_keep = kept.astype(np.float32)
    warnings = []

    def render(region, compact, table):
        canvas, masks = _place_product(rgba, alpha_keep, ordered, region)
        geos = [_geometry(m) for m in masks]
        return canvas, masks, geos

    attempts = [("inline", False, 230), ("inline", False, 150), ("inline-compact", True, 230), ("inline-compact", True, 150)]
    for mode, compact, margin in attempts:
        canvas, masks, geos = render((margin, margin, CANVAS - margin, CANVAS - margin), compact, False)
        for item, g in zip(items_by_piece, geos):
            if g.aspect >= 1.25 and item.length.value < item.width.value:
                raise MultiItemError(
                    "length_shorter_than_width",
                    f'"{item.name}": Length ({item.length.text}) is smaller than Width ({item.width.text}) but the item in the '
                    "photo is clearly longer than it is wide. Enter the longest dimension as Length.")
        try:
            elements = _layout_inline(list(zip(items_by_piece, geos)), masks, compact)
        except _LayoutFailed:
            continue
        out = _draw_elements(canvas, elements)
        return Result(out, mode, _ratio_warnings(items_by_piece, geos), _mapping(mapped, masks), elements, masks)

    # ---- fallback: numbered badges + measurement table (never overlaps by construction)
    band = 70 + (len(items) + 1) * 62
    top = CANVAS - band - 20
    canvas, masks, geos = render((150, 110, CANVAS - 150, top - 80), False, True)
    for item, g in zip(items_by_piece, geos):
        if g.aspect >= 1.25 and item.length.value < item.width.value:
            raise MultiItemError(
                "length_shorter_than_width",
                f'"{item.name}": Length ({item.length.text}) is smaller than Width ({item.width.text}) but the item in the '
                "photo is clearly longer than it is wide. Enter the longest dimension as Length.")
    badge_elements, on_item = _layout_badges(
        [(i + 1, m) for i, m in enumerate(masks)], [p.centroid for p in ordered])
    out = _draw_badges(canvas, badge_elements)
    out = _draw_table(out, items_by_piece, top)
    warnings = _ratio_warnings(items_by_piece, geos)
    if on_item:
        warnings.append("badge placed on item " + ",".join(str(n) for n in on_item))
    return Result(out, "table", warnings, _mapping(mapped, masks), badge_elements, masks, on_item)


def _mapping(mapped, masks):
    out = []
    for item, piece in mapped:
        ys, xs = np.nonzero(masks[piece.number - 1])
        out.append({"item": item.name, "piece": piece.number, "centroid": (float(xs.mean()), float(ys.mean()))})
    return out


def _ratio_warnings(items_by_piece, geos):
    """Advisory only: the entered L:W ratio differs a lot from the visible shape (possible mix-up)."""
    warnings = []
    for item, g in zip(items_by_piece, geos):
        entered = item.length.value / item.width.value
        ratio = max(g.aspect / entered, entered / g.aspect)
        if g.aspect >= 1.25 and ratio > 2.2:
            warnings.append(f"{item.name}: entered L:W ratio differs from the photo - check the mapping")
    return warnings


def build_piece_preview(image, segmenter=None, expected=0):
    """Numbered preview of the detected pieces (PNG-friendly RGB image) + the piece count.
    expected: number of items in the seller's list (0 = unknown). When more items are listed than shapes found,
    touching shapes are split exactly as the generation will split them, so the numbers match (V4)."""
    rgba = (segmenter or default_segmenter)(image)
    pieces, _alpha, kept = detect_pieces(rgba)
    if expected and expected > len(pieces):
        pieces, _ = split_touching(pieces, int(expected))
    ordered, reason = order_pieces(pieces)
    canvas, masks = _place_product(rgba, kept.astype(np.float32), ordered, (150, 230, CANVAS - 150, CANVAS - 150))
    arr = np.array(canvas)
    for number, m in enumerate(masks, 1):
        cx, cy = _pole(m)
        cv2.circle(arr, (int(cx), int(cy)), 34, (196, 48, 48), -1, cv2.LINE_AA)
    out = Image.fromarray(arr)
    dr = ImageDraw.Draw(out)
    for number, m in enumerate(masks, 1):
        dr.text(_pole(m), str(number), font=_font(40, True), fill=(255, 255, 255), anchor="mm")
    dr.text((CANVAS / 2, 90), f"Detected {len(ordered)} piece(s). Enter these numbers as Piece # for each item.",
            font=_font(40, True), fill=INK, anchor="mm")
    if reason:
        dr.text((CANVAS / 2, 150), "Automatic order is unclear here - Piece # is required.",
                font=_font(34), fill=(196, 48, 48), anchor="mm")
    return out, len(ordered)


# --------------------------------------------------------------------------------------
# 6. Entry point used by studio_generator.py
# --------------------------------------------------------------------------------------

@dataclass
class Output:
    content: bytes
    media_type: str
    headers: dict
    preview: bool


def _ascii_header(text, limit=240):
    return re.sub(r"[^\x20-\x7e]", "?", text)[:limit]


def run(image_bytes, items_json, segmenter=None):
    """Validate -> (segment) -> render. Raises MultiItemError for every client-correctable problem."""
    items, preview = parse_items_json(items_json)     # validate BEFORE any heavy work
    try:
        with Image.open(BytesIO(image_bytes)) as src:
            if src.width * src.height > 50_000_000:
                raise MultiItemError("invalid_image", "Reference image dimensions are too large.")
            from backend.services.memory_guard import draft
            image = ImageOps.exif_transpose(draft(src, 2000)).convert("RGB")   # draft: low-memory mode only
    except MultiItemError:
        raise
    except Exception:
        raise MultiItemError("invalid_image", "The reference image could not be read.")
    image.thumbnail((2000, 2000), Image.Resampling.LANCZOS)

    if preview:
        try:
            expected = int((json.loads(items_json) or {}).get("count") or 0)
        except (TypeError, ValueError, AttributeError):
            expected = 0
        img, count = build_piece_preview(image, segmenter, max(0, min(expected, MAX_ITEMS)))
        buf = BytesIO()
        img.save(buf, "PNG")
        return Output(buf.getvalue(), "image/png", {"X-DeMaison-Pieces": str(count)}, True)

    result = build_multi_item_dimension_image(image, items, segmenter)
    buf = BytesIO()
    result.image.convert("RGB").save(buf, "JPEG", quality=95, subsampling=0)
    headers = {"X-DeMaison-Dimension-Mode": result.mode}
    if result.warnings:
        headers["X-DeMaison-Dimension-Warnings"] = _ascii_header("; ".join(result.warnings))
    return Output(buf.getvalue(), "image/jpeg", headers, False)
