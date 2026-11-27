"""
Multi-item dimension images (2+ products) - Gemini-only generation with a guarded pipeline.

Pipeline (all steps use the existing paid Gemini key; nothing is drawn locally):

  0. preflight()          FREE. Local piece detection (same rembg/OpenCV code as the numbered preview).
                          Rejects a wrong piece count, an unclear item order (without Piece #) and an
                          impossible length/width entry BEFORE any paid call.
  1. check_mapping()      OPTIONAL (DEMAISON_MULTI_DIM_AI_PREFLIGHT=1). One small text-only Gemini request
                          that asks whether each seller item name plausibly matches the object at its box.
  2. build_prompt()       ONE paid image-edit request. Structured per-item brief, drawing style described in
                          TEXT (the sample image is never sent, so its products/numbers cannot leak).
  3. verify()             ONE small text-only Gemini request that BLINDLY transcribes the finished image.
                          It is never told the expected numbers.
  4. compare_observation() Python compares the transcription with the seller's numbers exactly.

No automatic paid retry exists anywhere in this module.
"""
import json
import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path

ROLES = ('length', 'width', 'height', 'depth')
ORDER_PHRASE = {'x': 'from left to right', 'y': 'from top to bottom'}


def style_reference_bytes():
    """Kept for compatibility. The sample image is deliberately NOT sent to Gemini any more."""
    return Path(__file__).with_name("multi_item_dimension_style.png").read_bytes()


def _printed(measure):
    """DEMAISON_DIMENSION_LOCAL_V4: the seller's digits exactly as typed (decimal comma -> dot)."""
    typed = getattr(measure, "typed", "") or ""
    return (typed or measure.text).replace(chr(44), chr(46))


def measurement_spec(items):
    return [dict(piece=item.piece if item.piece is not None else index,
                 name=item.name, **{field_name: f'{_printed(getattr(item, field_name))} {item.unit}'
                    for field_name in ROLES
                    if getattr(item, field_name) is not None})
            for index, item in enumerate(items, 1)]


# --------------------------------------------------------------------------------------
# 0. Free local preflight
# --------------------------------------------------------------------------------------

@dataclass
class Layout:
    count: int
    order_rule: str = 'from left to right'
    boxes: dict = field(default_factory=dict)      # piece number -> [left, top, right, bottom] (0..1)
    aspects: dict = field(default_factory=dict)    # piece number -> long side / short side of the cut-out
    advisories: list = field(default_factory=list)  # non-blocking notes
    # DEMAISON_MULTI_DIM_GEOMETRY_V1 (optional, free, local): piece number ->
    #   {"elongated": bool, "ends": [[x, y], [x, y]] (0..1, long-axis tips), "wide_end": 0 | 1 | None,
    #    "length_px": float}
    geometry: dict = field(default_factory=dict)
    # DEMAISON_MULTI_DIM_CANVAS_V1 (optional): the prepared white square canvas sent to Gemini
    # (multi_item_canvas.Canvas). When present, prompt coordinates refer to the canvas.
    canvas: object = None
    # DEMAISON_MULTI_DIM_GUIDES_V1 (optional): multi_item_guides.Plan - where every stroke and label goes.
    plan: object = None
    # DEMAISON_DIMENSION_LOCAL_V4: (photo thumbnail, cut-out, ordered pieces) so the local renderer can rebuild
    # the canvas at full output size and with more spacing when a stroke has no clear space.
    source: object = None


def _piece_boxes_and_aspects(ordered, np, cv2):
    boxes, aspects = {}, {}
    for piece in ordered:
        h, w = piece.mask.shape
        ys, xs = np.nonzero(piece.mask)
        boxes[piece.number] = [round(float(xs.min()) / w, 3), round(float(ys.min()) / h, 3),
                               round(float(xs.max()) / w, 3), round(float(ys.max()) / h, 3)]
        pts = cv2.findNonZero(piece.mask.astype(np.uint8))
        (_, _), (rw, rh), _ = cv2.minAreaRect(pts)
        aspects[piece.number] = max(rw, rh) / max(min(rw, rh), 1.0)
    return boxes, aspects


UNIT_TO_CM = {'cm': 1.0, 'mm': 0.1, 'in': 2.54}
SCALE_SPREAD_SUSPECT = 1.8     # cm-per-pixel spread across pieces that suggests a mapping problem
SCALE_SPREAD_OK = 1.35         # spread after a candidate swap that counts as "clearly consistent"
SCALE_SWAP_GAIN = 1.6          # the swap must also shrink the spread at least this much


def tip_axis(pts, np):
    """
    Visual long axis of a piece: the direction from one end tip to the other.
    A plain principal-axis fit is pulled off the tip-to-tip line by a heavy end (a spoon bowl, a fork head),
    which tilted the end points given to Gemini and the axis used to check the drawn line by several degrees.
    -> (centre, unit axis, tip_a, tip_b, lo, hi) with lo/hi the projection range on the axis.
    """
    centre = pts.mean(axis=0)
    vals, vecs = np.linalg.eigh(np.cov((pts - centre).T))
    axis = vecs[:, 1]
    tip_a = tip_b = None
    for _ in range(3):
        proj = (pts - centre) @ axis
        lo, hi = float(proj.min()), float(proj.max())
        span = max(hi - lo, 1.0)
        tip_a = pts[proj <= lo + 0.03 * span].mean(axis=0)
        tip_b = pts[proj >= hi - 0.03 * span].mean(axis=0)
        d = tip_b - tip_a
        norm = float(np.hypot(*d))
        if norm < 1.0:
            break
        axis = d / norm
    proj = (pts - centre) @ axis
    return centre, axis, tip_a, tip_b, float(proj.min()), float(proj.max())


def _piece_geometry(ordered, np, cv2):
    """Long-axis tips, wide end and pixel length of each piece (normalised to the photo). Never raises."""
    out = {}
    for piece in ordered:
        try:
            h, w = piece.mask.shape
            ys, xs = np.nonzero(piece.mask)
            pts = np.stack([xs, ys], axis=1).astype(np.float64)
            (_, _), (rw, rh), _ = cv2.minAreaRect(pts.astype(np.float32))
            long_px, short_px = max(rw, rh), max(min(rw, rh), 1.0)
            centre, axis, tip_a, tip_b, lo, hi = tip_axis(pts, np)
            proj = (pts - centre) @ axis
            span = max(hi - lo, 1.0)
            perp = (pts - centre) @ np.array([-axis[1], axis[0]])
            near_a = proj < lo + 0.25 * span
            near_b = proj > hi - 0.25 * span
            wa = float(np.ptp(perp[near_a])) if near_a.any() else 0.0
            wb = float(np.ptp(perp[near_b])) if near_b.any() else 0.0
            wide = None
            if max(wa, wb) > 1.25 * max(min(wa, wb), 1.0):
                wide = 0 if wa > wb else 1
            ends = [[round(float(tip_a[0]) / w, 3), round(float(tip_a[1]) / h, 3)],
                    [round(float(tip_b[0]) / w, 3), round(float(tip_b[1]) / h, 3)]]
            # Present the ends in reading order (left end first, or upper end first for near-vertical pieces).
            if (abs(ends[0][0] - ends[1][0]) >= 0.02 and ends[0][0] > ends[1][0]) or \
                    (abs(ends[0][0] - ends[1][0]) < 0.02 and ends[0][1] > ends[1][1]):
                ends.reverse()
                wide = None if wide is None else 1 - wide
            out[piece.number] = {"elongated": long_px / short_px >= 1.25, "ends": ends, "wide_end": wide,
                                 "length_px": float(long_px)}
        except Exception:
            continue
    return out


def _spread(values):
    values = [v for v in values if v > 0]
    return max(values) / min(values) if len(values) >= 2 else 1.0


def scale_consistency(by_piece, geometry):
    """
    In a flat-lay photo every piece is photographed at (nearly) the same scale, so
    pixel length / entered length should be similar for every piece. Returns (advisories, suspect_swap)
    where suspect_swap is (name_a, name_b) when exchanging those two items' values would make an
    otherwise clearly inconsistent set consistent - strong evidence that two rows are in the wrong order.
    """
    rows = []
    for number, item in by_piece.items():
        geo = geometry.get(number)
        if not geo:
            return [], None
        cm = item.length.value * UNIT_TO_CM.get(item.unit, 1.0)
        rows.append((number, item, geo["length_px"], cm))
    if len(rows) < 2:
        return [], None
    ratios = [px / cm for _, _, px, cm in rows]
    spread = _spread(ratios)
    if spread < SCALE_SPREAD_SUSPECT:
        return [], None
    for i in range(len(rows)):
        for j in range(i + 1, len(rows)):
            trial = list(ratios)
            trial[i] = rows[i][2] / rows[j][3]
            trial[j] = rows[j][2] / rows[i][3]
            if _spread(trial) <= SCALE_SPREAD_OK and spread / _spread(trial) >= SCALE_SWAP_GAIN:
                return ([f"{rows[i][1].name} and {rows[j][1].name}: the entered lengths fit the photo much better "
                         "the other way round - check the item order"], (rows[i][1].name, rows[j][1].name))
    median = sorted(ratios)[len(ratios) // 2]
    odd = [rows[k][1].name for k, r in enumerate(ratios) if max(r / median, median / r) >= SCALE_SPREAD_SUSPECT]
    note = (", ".join(odd[:3]) + ": entered length does not match its size in the photo relative to the other items"
            if odd else "the entered lengths do not match the relative sizes of the items in the photo")
    return [note + " - check the mapping"], None


def preflight(data, items, mid, canvas_size=None, local_only=False):
    """
    FREE validation before any paid call. -> Layout. Raises mid.MultiItemError (HTTP 422) when the
    mapping between the entered items and the pieces in the photo is not trustworthy.
    """
    from io import BytesIO
    import cv2
    import numpy as np
    from PIL import Image, ImageOps
    try:
        with Image.open(BytesIO(data)) as src:
            if src.width * src.height > 50_000_000:
                raise mid.MultiItemError("invalid_image", "Reference image dimensions are too large.")
            from backend.services.memory_guard import draft
            image = ImageOps.exif_transpose(draft(src, 2000)).convert("RGB")   # draft: low-memory mode only
    except mid.MultiItemError:
        raise
    except (OSError, ValueError, Image.DecompressionBombError):
        raise mid.MultiItemError("invalid_image", "The reference photo could not be read as an image.")
    image.thumbnail((2000, 2000), Image.Resampling.LANCZOS)
    rgba = mid.default_segmenter(image)
    pieces, _, _ = mid.detect_pieces(rgba)
    touching_split = False
    if len(pieces) < len(items) and hasattr(mid, "split_touching"):
        pieces, touching_split = mid.split_touching(pieces, len(items))
    if len(pieces) != len(items):
        raise mid.MultiItemError(
            "item_count_mismatch",
            f"The photo shows {len(pieces)} separate piece(s) but you entered {len(items)} item(s). "
            "Items that touch or overlap in the photo are detected as one piece. Use a photo where every item "
            "is separate, or correct the item list. 'Preview piece numbers' shows what was detected. "
            "No image credits were used.")
    ordered, reason = mid.order_pieces(pieces)
    manual = items[0].piece is not None
    if reason and not manual:
        raise mid.MultiItemError(
            "item_order_ambiguous",
            f"The order of the pieces in the photo cannot be matched automatically ({reason}). "
            "Click 'Preview piece numbers' and enter a Piece # for each item so no measurement is assigned "
            "to the wrong item. No image credits were used.")
    boxes, aspects = _piece_boxes_and_aspects(ordered, np, cv2)
    first, last = ordered[0].centroid, ordered[-1].centroid
    dx, dy = last[0] - first[0], last[1] - first[1]
    axis = 'x' if abs(dx) >= 0.35 * max((dx * dx + dy * dy) ** 0.5, 1e-9) else 'y'
    layout = Layout(count=len(pieces), order_rule=ORDER_PHRASE[axis], boxes=boxes, aspects=aspects)
    if touching_split:
        layout.advisories.append("some products touch in the photo and were separated automatically - "
                                 "check the numbered preview")
    layout.geometry = _piece_geometry(ordered, np, cv2)
    by_piece = {it.piece: it for it in items} if manual else {n: it for n, it in enumerate(items, 1)}
    for number, item in by_piece.items():
        aspect = aspects.get(number, 1.0)
        if aspect >= 1.25 and item.length.value < item.width.value:
            raise mid.MultiItemError(
                "length_shorter_than_width",
                f'"{item.name}": Length ({item.length.text}) is smaller than Width ({item.width.text}) but the item '
                "in the photo is clearly longer than it is wide. Enter the longest dimension as Length. "
                "No image credits were used.")
        entered = item.length.value / item.width.value
        if aspect >= 1.25 and max(aspect / entered, entered / aspect) > 2.2:
            layout.advisories.append(f"{item.name}: entered L:W ratio differs from the photo - check the mapping")
    # DEMAISON_MULTI_DIM_GEOMETRY_V1: cross-piece scale consistency (free). A confident swap blocks the paid
    # request (HTTP 422) unless DEMAISON_MULTI_DIM_SCALE_CHECK=advisory; "off" disables the check.
    import os
    mode = os.getenv("DEMAISON_MULTI_DIM_SCALE_CHECK", "strict").strip().lower()
    if mode != "off" and layout.geometry:
        notes, swap = scale_consistency(by_piece, layout.geometry)
        if swap and mode == "strict":
            raise mid.MultiItemError(
                "item_order_suspect",
                f'The entered lengths of "{swap[0]}" and "{swap[1]}" match the photo only if those two items are '
                "swapped. Check the item order (or Piece #) and the values before generating. "
                "No image credits were used.")
        layout.advisories.extend(notes)
    # DEMAISON_MULTI_DIM_CANVAS_V1: products cut out (same segmentation) onto a clean white square canvas with
    # margins for the lines and labels. Falls back to the raw photo if anything goes wrong.
    if local_only:
        # DEMAISON_MEMORY_V5: the local renderer rebuilds the canvas at output size from `source`; the
        # 1536 px canvas and plan below were only needed by the Gemini renderer (saves ~100 MB peak).
        layout.source = (image, rgba, ordered)
        return layout
    if os.getenv("DEMAISON_MULTI_DIM_CANVAS", "1").strip() != "0":
        try:
            from backend.services.multi_item_canvas import build_canvas
            layout.source = (image, rgba, ordered)
            layout.canvas = build_canvas(image, rgba, ordered) if not canvas_size else \
                build_canvas(image, rgba, ordered, size=canvas_size)
        except Exception as exc:
            print(f"[MAISON STUDIO] multi-item canvas unavailable, sending the original photo: {exc}", flush=True)
            layout.canvas = None
    # DEMAISON_MULTI_DIM_GUIDES_V1: free layout plan of every stroke and label on the canvas.
    if layout.canvas is not None:
        from backend.services import multi_item_guides as guides
        if guides.guides_enabled():
            try:
                layout.plan = guides.plan_annotations(layout.canvas, items)
                layout.canvas.plan = layout.plan
                layout.advisories.extend(layout.plan.conflicts[:3])
            except Exception as exc:
                print(f"[MAISON STUDIO] multi-item layout plan unavailable, sending the clean canvas: {exc}", flush=True)
                layout.plan = None
    return layout


def source_positions(data, count, mid):
    """Kept for compatibility: piece number -> normalized box."""
    layout = preflight(data, [_ProbeItem(i) for i in range(count)], mid)
    return layout.boxes


class _ProbeItem:
    def __init__(self, index):
        self.piece = index + 1
        self.name = f"piece {index + 1}"
        self.length = self.width = type("M", (), {"value": 1.0, "text": "1"})()


# --------------------------------------------------------------------------------------
# 1. Optional AI mapping check (text only, cheap, before the image request)
# --------------------------------------------------------------------------------------

def check_mapping(client, types, model, original_part, items, layout):
    """-> (issues, (input_tokens, output_tokens)). Only a CONFIDENT contradiction is reported."""
    spec = sorted(measurement_spec(items), key=lambda row: row['piece'])
    lines = [f"Piece {row['piece']} box={layout.boxes.get(row['piece'])} seller name=\"{row['name']}\"" for row in spec]
    prompt = ("MAPPING CHECK before any image is generated. The photo shows " + str(len(spec)) + " separate product pieces, "
              f"numbered {layout.order_rule}. Box = [left, top, right, bottom] as fractions of the photo.\n"
              + "\n".join(lines)
              + "\nFor each piece say whether the object inside that box plausibly is what the seller name says. "
              "Answer \"mismatch\" ONLY when you are confident the name describes a clearly DIFFERENT kind of object "
              "(for example the name says Knife but the object is clearly a spoon). Generic names or any doubt -> \"ok\". "
              "Do not read or invent any measurements. Return JSON only: "
              "{\"pieces\": [{\"piece\": 1, \"verdict\": \"ok\" or \"mismatch\", \"seen\": \"short description\"}]}")
    usage = (0, 0)
    try:
        response = client.models.generate_content(
            model=model, contents=[types.Content(role='user', parts=[original_part, types.Part.from_text(text=prompt)])],
            config=types.GenerateContentConfig(response_mime_type='application/json', temperature=0))
        usage = _usage(response)
        data = json.loads(response.text)
        names = {row['piece']: row['name'] for row in spec}
        issues = []
        for row in data.get('pieces', []):
            if str(row.get('verdict', '')).lower() == 'mismatch' and row.get('piece') in names:
                issues.append(f'Piece {row["piece"]} looks like "{_clip(row.get("seen"), 40)}" but is mapped to "{names[row["piece"]]}"')
        return issues, usage
    except Exception:
        return [], usage          # advisory step: an unreadable answer never blocks the request


# --------------------------------------------------------------------------------------
# 2. Image-edit prompt
# --------------------------------------------------------------------------------------

STYLE_TEXT = (
    "DRAWING STYLE (match exactly): thin solid black straight lines of one uniform weight with flat, blunt ends. "
    "NO arrowheads, NO end ticks or caps, NO dashed or dotted lines, NO colour, NO boxes, NO frames. "
    "Each item gets its own lines, each drawn parallel or perpendicular to THAT item's own axis. "
    "Length line: runs parallel to the item's longest axis, a small gap outside the item, always on the same side "
    "of every item, and spans the COMPLETE visible item exactly from its first end tip to its last end tip - one "
    "unbroken straight line, never shorter than the item, never stopping halfway, never extending far past it. "
    "Width line: a short line perpendicular to the length axis, just outside the item at its widest end or section, "
    "spanning exactly that width. "
    "Height/depth line: ONLY for an item that lists one - a short separate line near the opposite end of that item. "
    "Labels: plain black upright sans-serif text, one size for every label, placed immediately beside their own line "
    "(never on top of a product or another line) and turned to run parallel to that line. "
    "Label format is exactly the listed text, e.g. a number with a dot as the decimal separator, a space, then the unit.")


def _frame(layout):
    """(boxes, geometry) in the coordinates of the image Gemini receives."""
    canvas = getattr(layout, "canvas", None) if layout is not None else None
    if canvas is not None:
        return canvas.boxes, canvas.geometry
    if layout is None:
        return {}, {}
    return layout.boxes, getattr(layout, "geometry", None) or {}


def _locator(row, layout, positions):
    bounds = (positions or {}).get(row['piece'])
    if bounds is None and layout is not None:
        bounds = _frame(layout)[0].get(row['piece'])
    if bounds is None:
        return ''
    l, t, r, b = bounds
    return (f"; located about {round(l * 100)}-{round(r * 100)}% across and "
            f"{round(t * 100)}-{round(b * 100)}% down the image")


def _geometry_hint(row, layout):
    geo = _frame(layout)[1].get(row['piece'])
    if not geo or not geo.get("ends"):
        return ''
    if not geo.get("elongated"):
        return "; it is a compact item: draw its length line along its longest visible extent"
    (x1, y1), (x2, y2) = geo["ends"]
    text = (f"; its long axis runs from its end at about ({round(x1 * 100)}% across, {round(y1 * 100)}% down) "
            f"to its other end at about ({round(x2 * 100)}% across, {round(y2 * 100)}% down)")
    if geo.get("wide_end") in (0, 1):
        wx, wy = geo["ends"][geo["wide_end"]]
        text += f"; its widest part is at the end near ({round(wx * 100)}%, {round(wy * 100)}%)"
    return text


def build_prompt(items, numbered_reference=False, positions=None, style_reference=False, note="", layout=None):
    spec = sorted(measurement_spec(items), key=lambda row: row['piece'])
    order_rule = layout.order_rule if layout is not None else 'from left to right'
    blocks, inventory = [], []
    for row in spec:
        fields = [(f, row[f]) for f in ROLES if f in row]
        inventory.extend(text for _, text in fields)
        rule = {'length': 'long line along the whole item', 'width': 'short line across its widest part',
                'height': 'short separate height line', 'depth': 'short separate depth line'}
        lines = "; ".join(f'{f}: write "{text}" on its {rule[f]}' for f, text in fields)
        position = f"item number {row['piece']} counted {order_rule}"
        blocks.append(f"- Piece {row['piece']} ({row['name']}), the {position}{_locator(row, layout, positions)}"
                      f"{_geometry_hint(row, layout)}: {lines}")
    total = len(inventory)
    guidance = str(note or '').strip()[:600] or 'None'
    plan = getattr(layout, "plan", None) if getattr(layout, "canvas", None) is not None else None
    if plan is not None:
        from backend.services.multi_item_guides import guide_prompt
        opening = (f"EDIT the attached image: the seller's {len(spec)} real products already placed on a clean white square canvas, "
                   "plus thin MAGENTA layout guides showing exactly where every measurement line and label goes. Keep the "
                   "canvas size and framing exactly: do not zoom, crop, re-frame, add padding or move anything. Every product "
                   "keeps its exact pixels - position, angle, shape, proportions, handle, finish and colour. Do not redraw, "
                   "retouch, idealise or restyle any product. No new, missing, duplicated or substituted objects, and no "
                   "shapes, shadows, props or decorations of any kind; the white background stays pure white. ONLY turn the "
                   "magenta guides into thin black measurement lines and their labels, as listed under LAYOUT GUIDES.")
        guides_text = "\n\n" + guide_prompt(plan)
    elif getattr(layout, "canvas", None) is not None:
        guides_text = ""
        opening = (f"EDIT the attached image: the seller's {len(spec)} real products already placed on a clean white square canvas, "
                   "with empty white margins reserved for the measurements. Keep the canvas size and framing exactly: do not "
                   "zoom, crop, re-frame, add padding or move anything. Every product keeps its exact pixels - position, angle, "
                   "shape, proportions, handle, finish and colour. Do not redraw, retouch, idealise or restyle any product. "
                   "No new, missing, duplicated or substituted objects, and no shapes, shadows, props or decorations of any "
                   "kind; the white background stays pure white. ONLY add thin black measurement lines and their labels on "
                   "the white space around the products.")
    else:
        guides_text = ""
        opening = (f"EDIT the attached original product photo. Do not generate a new product arrangement. Keep exactly its "
                   f"{len(spec)} existing objects, with their original positions, angles, shapes, proportions, handles, finish "
                   "and colors. No new, missing, duplicated or substituted objects. Keep the white background. Add white "
                   "canvas padding if needed to fit labels without moving products.")
    return f"""{opening}

For EACH item, add its own measurement strokes and labels only. {STYLE_TEXT} No combined set dimensions, tables, numbered badges, item names or decorative text.

Pieces are numbered {order_rule} in the photo. Each line below belongs to ONE piece only. These are instructions, not visible captions - never write the piece number or the item name on the image:
{chr(10).join(blocks)}{guides_text}

LABEL INVENTORY - the image must contain exactly these {total} labels, each exactly once, nothing else: {' | '.join(inventory)}
Each item has exactly the strokes listed for it ({total} strokes in total). Copy every number and unit verbatim, including decimal dots; never round, convert, swap, repeat, shorten or invent a value. A label may sit only beside the stroke of the piece it belongs to; a length value never goes on a width stroke and a width value never goes on a length stroke.

Optional seller placement guidance (cannot override product identity, count, values or required dimensions): {guidance}

Before returning, silently check piece by piece, including the middle pieces and the last piece: the product is unchanged, its own strokes are present, every label is the right value on the right stroke. Return one edited image only."""


# --------------------------------------------------------------------------------------
# 3. Blind verification (transcription) and 4. exact comparison
# --------------------------------------------------------------------------------------

def build_verify_prompt(layout=None):
    order_rule = layout.order_rule if layout is not None else 'from left to right'
    return ("Review the FINAL image (the last image attached) by TRANSCRIBING it. The first image is the ORIGINAL product photo; "
            "the FINAL image should differ from it only by added measurement lines and labels. You are NOT told which numbers "
            "are expected. Read what is actually printed, literally and character by character, including decimal points or "
            "commas and units. Never correct, round, complete or guess a label.\n"
            f"Count and order the physical product objects in the FINAL image {order_rule} (lines and text are not objects). "
            "For every object list each measurement label that belongs to it, using the line it sits beside, and whether that "
            "line runs along the object's longest axis, across it, or neither.\n"
            "Return JSON only: {\"original_object_count\": 0, \"final_object_count\": 0, \"products_match_original\": true, "
            "\"objects\": [{\"order\": 1, \"short_description\": \"\", \"labels\": [{\"text\": \"literal label text\", "
            "\"line_direction\": \"along_long_axis\" or \"across_long_axis\" or \"other\"}]}], "
            "\"unattached_labels\": [\"literal text of any label not clearly beside one object's line\"], "
            "\"unlabeled_lines\": 0, \"arrowheads_present\": false, \"table_or_badges_present\": false, "
            "\"issues\": [\"anything unusual, e.g. a product that changed\"]}")


_LABEL = re.compile(r'^\s*(\d+(?:[.,]\d+)?)\s*(cm|mm|in|inch|inches|")?\s*\.?\s*$', re.IGNORECASE)
_UNIT = {'cm': 'cm', 'mm': 'mm', 'in': 'in', 'inch': 'in', 'inches': 'in', '"': 'in'}


def parse_label(text):
    """-> (Decimal or None, unit or None, used_comma)."""
    match = _LABEL.match(str(text or '').replace('\u00a0', ' ').replace('\u2009', ' '))
    if not match:
        return None, None, False
    raw, unit = match.group(1), match.group(2)
    try:
        value = Decimal(raw.replace(',', '.'))
    except InvalidOperation:
        return None, None, False
    return value, (_UNIT[unit.lower()] if unit else None), ',' in raw


def compare_observation(observed, spec):
    """Exact programmatic comparison of the blind transcription with the seller's data -> list of issues."""
    expected_pieces = sorted(spec, key=lambda row: row['piece'])
    count = len(expected_pieces)
    issues = []
    if not isinstance(observed, dict) or not isinstance(observed.get('objects'), list):
        return ['The verifier did not return per-object readings, so the measurements could not be confirmed']
    objects = observed['objects']
    if observed.get('final_object_count') != count or len(objects) != count:
        issues.append(f"The image shows {observed.get('final_object_count')} product(s); {count} expected")
    if observed.get('original_object_count') != count:
        issues.append(f"The original photo was read as {observed.get('original_object_count')} product(s); {count} expected")
    if observed.get('products_match_original') is not True:
        issues.append('The products in the image do not match the original photo')
    if observed.get('arrowheads_present') is not False:
        issues.append('Arrowheads or end caps are present')
    if observed.get('table_or_badges_present') is not False:
        issues.append('A table or numbered badges are present')
    if observed.get('unlabeled_lines') is None:
        issues.append('The verifier did not report whether extra lines exist')
    elif observed.get('unlabeled_lines') not in (0, '0'):
        issues.append(f"{observed.get('unlabeled_lines')} line(s) have no matching label (extra measurement lines)")
    if observed.get('unattached_labels'):
        issues.append('Labels not attached to any product: ' + ', '.join(_clip(x, 20) for x in observed['unattached_labels'][:4]))
    by_order = {}
    for obj in objects:
        if isinstance(obj, dict):
            by_order.setdefault(obj.get('order'), obj)
    for row in expected_pieces:
        order = row['piece']
        where = f"Piece {order} ({row['name']})"
        obj = by_order.get(order)
        if obj is None or not isinstance(obj.get('labels'), list):
            issues.append(f"{where}: no readings returned")
            continue
        expected = [(f, row[f]) for f in ROLES if f in row]
        want = []
        for role, text in expected:
            number, unit, _ = parse_label(text)
            want.append((role, text, number, unit))
        seen = []
        for label in obj['labels']:
            label = label if isinstance(label, dict) else {'text': label}
            number, unit, comma = parse_label(label.get('text'))
            seen.append((str(label.get('text')), number, unit, comma, label.get('line_direction')))
        used, matched = set(), {}
        for role, text, number, unit in want:
            for index, (shown, value, shown_unit, comma, direction) in enumerate(seen):
                if index not in used and value is not None and value == number:
                    used.add(index)
                    matched[role] = (shown, shown_unit, comma, direction)
                    break
        leftovers = [seen[i] for i in range(len(seen)) if i not in used]
        missing = [(role, text) for role, text, _, _ in want if role not in matched]
        for (role, text), left in zip(missing, leftovers):
            issues.append(f"{where}: {role} shows \"{_clip(left[0], 20)}\" instead of \"{text}\"")
        for role, text in missing[len(leftovers):]:
            issues.append(f"{where}: {role} \"{text}\" is missing")
        for left in leftovers[len(missing):]:
            issues.append(f"{where}: extra or duplicated label \"{_clip(left[0], 20)}\"")
        for role, text, number, unit in want:
            if role not in matched:
                continue
            shown, shown_unit, comma, direction = matched[role]
            if comma:
                issues.append(f"{where}: \"{_clip(shown, 20)}\" uses a decimal comma")
            if shown_unit != unit:
                issues.append(f"{where}: {role} \"{_clip(shown, 20)}\" has the wrong or missing unit (expected {unit})")
            unique = sum(1 for _, _, n, _ in want if n == number) == 1
            if unique and role == 'length' and direction == 'across_long_axis':
                issues.append(f"{where}: length and width appear interchanged")
            if unique and role == 'width' and direction == 'along_long_axis':
                issues.append(f"{where}: length and width appear interchanged")
    return issues


@dataclass
class Verdict:
    status: str                     # passed | failed | unavailable
    issues: list = field(default_factory=list)
    usage: tuple = (0, 0)
    observed: object = None


def verify(client, types, model, references, image_bytes, items, layout=None):
    """ONE blind transcription request + exact comparison. Never regenerates. -> Verdict."""
    mime = 'image/png' if image_bytes.startswith(b'\x89PNG') else 'image/jpeg'
    usage = (0, 0)
    try:
        response = client.models.generate_content(model=model, contents=[types.Content(role='user', parts=[
            *references, types.Part.from_bytes(data=image_bytes, mime_type=mime),
            types.Part.from_text(text=build_verify_prompt(layout))])],
            config=types.GenerateContentConfig(response_mime_type='application/json', temperature=0))
        usage = _usage(response)
        data = parse_json_object(_response_text(response))
    except Exception as exc:
        # DEMAISON_REVIEW_DIAGNOSTICS_V1: the cause used to be swallowed silently ("Verification could not be
        # completed" with nothing in the logs). Log it so a real failure can be diagnosed.
        print(f"[MAISON STUDIO] multi-item review unavailable: {type(exc).__name__}: {str(exc)[:300]}", flush=True)
        return Verdict('unavailable', ['Verification could not be completed; check every measurement before approval'], usage)
    model_notes = [str(x) for x in data.get('issues', [])[:3]] if isinstance(data.get('issues'), list) else []
    problems = compare_observation(data, measurement_spec(items))
    if not problems and not model_notes:
        return Verdict('passed', [], usage, data)
    if not problems:
        # Everything compared equal; the verifier only added a remark. Surface it, do not fail on it.
        return Verdict('passed', model_notes, usage, data)
    return Verdict('failed', model_notes + problems, usage, data)


def review(client, types, model, references, image_bytes, items, numbered_reference=False):
    """Backward-compatible wrapper -> (header, warning, usage). Never regenerates."""
    verdict = verify(client, types, model, references, image_bytes, items)
    header = {'passed': 'multi_item_review_passed', 'failed': 'multi_item_review_failed',
              'unavailable': 'multi_item_review_unavailable'}[verdict.status]
    return header, warning_text(verdict), verdict.usage


def warning_text(verdict):
    if verdict.status == 'passed' and not verdict.issues:
        return ''
    prefix = 'Multi-item review: ' if verdict.status != 'unavailable' else ''
    return re.sub(r'[^\x20-\x7e]', '?', prefix + '; '.join(verdict.issues[:5]))[:240]


# --------------------------------------------------------------------------------------

def _response_text(response):
    """Text of a Gemini response; explains an empty answer (blocked, token limit ...) instead of returning None."""
    try:
        text = response.text
    except Exception as exc:                       # the SDK raises when the answer has no text part
        text = None
        reason = exc
    else:
        reason = None
    if not text:
        finish = None
        try:
            finish = response.candidates[0].finish_reason
        except Exception:
            pass
        raise ValueError(f"empty review answer (finish_reason={finish}, {reason or 'no text'})")
    return text


def parse_json_object(text):
    """
    JSON object from a model answer. Accepts plain JSON, JSON inside ``` fences, leading/trailing prose, and a
    one-element list wrapping the object. Raises ValueError otherwise.
    """
    raw = str(text or "").strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```[a-zA-Z]*\s*", "", raw)
        raw = re.sub(r"\s*```\s*$", "", raw)
    try:
        data = json.loads(raw)
    except ValueError:
        start = min([i for i in (raw.find("{"), raw.find("[")) if i >= 0], default=-1)
        if start < 0:
            raise ValueError("no JSON in the review answer")
        data, _ = json.JSONDecoder().raw_decode(raw[start:])
    if isinstance(data, list) and len(data) == 1 and isinstance(data[0], dict):
        data = data[0]
    if not isinstance(data, dict):
        raise ValueError("the review answer is not a JSON object")
    return data


def _usage(response):
    meta = getattr(response, 'usage_metadata', None)
    return (int(getattr(meta, 'prompt_token_count', 0) or 0), int(getattr(meta, 'candidates_token_count', 0) or 0))


def _clip(value, limit):
    return re.sub(r'[^\x20-\x7e]', '?', str(value if value is not None else ''))[:limit]
