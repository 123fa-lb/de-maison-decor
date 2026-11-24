# DEMAISON_SINGLE_DIMENSION_V1
"""
Single-product DIMENSION image: one authoritative Gemini prompt + exact local validation.

WHY THIS MODULE EXISTS
----------------------
studio_generator.generate() used to build the single-product dimension prompt by stacking eleven
historical blocks (V7, V8, V13, V14, V15, V17, V18, V22, "DIMENSION_ONLY", "ARROWS_V2" ...).
Several of them contradicted each other:
  * V8 / V13 told Gemini "Do not add any text, rulers, arrows or numbers - the server adds them",
    while V15 / V17 / V22 / ARROWS_V2 told it to draw arrows and labels itself. The server no
    longer draws anything, so the "server will add" blocks were simply wrong.
  * The values were sent as "width / height / depth", but the late blocks described the axes as
    "LENGTH / BREADTH / HEIGHT". The frontend labels the `width` field "Length (L)" and the `depth`
    field "Breadth (B)", so the model had to guess which number belonged to which axis.
  * The values were sent twice (once raw, once with comma -> dot).

This module replaces all of that with ONE prompt that names each physical axis explicitly, lists
every label exactly once, and describes the drawing style of the client's reference image (a single
product on white, thin black lines with arrowheads at both ends, a value label beside each line).

Rendering still comes ONLY from Gemini. Local code here validates the seller's numbers before any
paid call and (optionally) compares a blind transcription of the finished image with them.

Pure functions, no network, no third-party imports: fully testable offline.
"""

import json
import re
from decimal import Decimal, InvalidOperation

UNITS = ("cm", "mm", "in")

# Field name (as sent by the frontend) -> physical axis. The frontend shows:
#   width -> "Length (L)", depth -> "Breadth (B)", height -> "Height (H)".
AXES = ("height", "width", "depth")
AXIS_TITLE = {
    "height": "HEIGHT (vertical extent, from the surface the product stands on to its highest point)",
    "width": "LENGTH / WIDTH (left-to-right extent across the product's front)",
    "depth": "BREADTH / DEPTH (front-to-back extent)",
}
AXIS_DIRECTION = {"height": "vertical", "width": "left_right", "depth": "front_back"}

_NUMBER = re.compile(r"^(?:\d+(?:\.\d+)?|\.\d+)$")


class DimensionInputError(ValueError):
    """Seller-correctable problem (HTTP 422). Raised BEFORE any paid request."""


def format_value(raw):
    """
    Seller text -> printed text, or None when blank. Keeps the digits exactly as typed (so "4.50"
    stays "4.50"), only turning a decimal comma into a period and ".5" into "0.5".
    Raises DimensionInputError for anything that is not a positive decimal number.
    """
    text = str(raw if raw is not None else "").strip().replace(" ", "").replace(" ", "")
    if not text:
        return None
    text = text.replace(",", ".")
    if not _NUMBER.match(text):
        raise DimensionInputError(f'"{str(raw)[:20]}" is not a valid measurement. Enter a positive number such as 4.5.')
    if text.startswith("."):
        text = "0" + text
    try:
        value = Decimal(text)
    except InvalidOperation:
        raise DimensionInputError(f'"{str(raw)[:20]}" is not a valid measurement.')
    if value <= 0 or value > 100000:
        raise DimensionInputError(f'"{text}" is out of range. Measurements must be greater than 0.')
    return text


def normalise_unit(unit):
    u = str(unit or "cm").strip().lower()
    if u not in UNITS:
        raise DimensionInputError(f'Unit "{str(unit)[:10]}" is not supported. Use cm, mm or in.')
    return u


def single_dimension_spec(width="", height="", depth="", unit="cm"):
    """
    -> list of {"axis", "text", "value"} in drawing order (height, width, depth), only for the
    fields the seller actually filled in. Raises DimensionInputError.
    """
    u = normalise_unit(unit)
    spec = []
    for axis, raw in (("height", height), ("width", width), ("depth", depth)):
        text = format_value(raw)
        if text is None:
            continue
        spec.append({"axis": axis, "text": f"{text} {u}", "value": Decimal(text), "unit": u})
    return spec


_PLACEMENT = {
    "height": ("a VERTICAL line just outside the RIGHT side of the product, running from the level of the "
               "product's lowest point (where it rests) up to the level of its highest point. The label sits "
               "beside the middle of this line, outside it, turned to read along the line."),
    "width": ("a line just BELOW the product, parallel to its front bottom edge (follow the perspective of the "
              "base if the photo shows the product at an angle), spanning exactly from the product's leftmost "
              "to its rightmost point. The label sits centred just below this line."),
    "depth": ("a SHORT line along the receding side of the base, at the lower LEFT of the product, running "
              "front-to-back (diagonal in a three-quarter view). If the photo is a straight front view, draw it as "
              "a short diagonal line receding from the lower-left base corner. The label sits beside this line, "
              "outside it."),
}


def build_dimension_prompt(spec, note=""):
    """ONE complete prompt for the single paid image request. `spec` from single_dimension_spec()."""
    if not spec:
        raise DimensionInputError("Dimension images require real measurements")
    present = {row["axis"] for row in spec}
    inventory = [row["text"] for row in spec]
    lines = []
    for row in spec:
        lines.append(f'- {AXIS_TITLE[row["axis"]]}: write exactly "{row["text"]}" on {_PLACEMENT[row["axis"]]}')
    absent = [AXIS_TITLE[a].split(" (")[0] for a in AXES if a not in present]
    absent_line = ("\nNo value was supplied for: " + ", ".join(absent) +
                   ". Draw NO line and NO label for it, and never estimate it." if absent else "")
    guidance = " ".join(str(note or "").split())[:600] or "None"
    return f"""EDIT the attached product photograph into ONE finished premium e-commerce PRODUCT DIMENSIONS image. The first attached photograph is the source of truth for the product.

PRODUCT (do not change it)
- Show exactly ONE product, the same physical item: identical silhouette, proportions, colours, materials, finish, patterns, engravings, text and number of parts. Do not redesign, simplify, mirror, stretch or duplicate it.
- Keep the photograph's own viewing angle. A slight three-quarter view that shows the front and one side is ideal when the photo already shows it; never invent unseen sides.
- Pure white (#FFFFFF) seamless background with only a soft natural contact shadow. No props, scenery, panels, frames or borders.
- The whole product is visible, centred and large (about 55-70 percent of the canvas height), with generous white space on every side so every line and label fits OUTSIDE the product and fully inside the canvas.

MEASUREMENTS TO DRAW - exactly {len(spec)}, each exactly once, each on its own physical axis
{chr(10).join(lines)}{absent_line}

DRAWING STYLE (match exactly)
- Thin, solid, black straight lines of one uniform weight, each with a small solid black arrowhead at BOTH ends that touches the start and end of the measured extent.
- Lines sit just outside the product silhouette, never crossing or covering the product, never touching each other or another label.
- Labels: plain black sans-serif text, all the same size, clearly readable, placed right beside their own line. Each label is ONLY the value and unit listed above (a number, a space, the unit). No axis names or letters (no "H", "W", "L", "B", "Height", "Width"), no colons, no extra words.
- Decimal separator is a period: write 4.5 cm, never 4,5 cm.

LABEL INVENTORY - the image must contain exactly these {len(inventory)} labels and no other text or numbers: {" | ".join(inventory)}
Copy every number and unit verbatim. Never round, convert units, re-format, swap two values between axes, repeat a value, or add a value that is not listed. A height value goes only on the vertical line; a length/width value only on the left-to-right line; a breadth/depth value only on the front-to-back line.

NOT ALLOWED: titles, captions, logos, icons, rulers, tables, inset photos, collage, watermark, coloured lines or decorative graphics.

Optional seller placement guidance (cannot change the product, the values, the units or which axis each value belongs to): {guidance}

Before returning, silently check: one unchanged product on white; every listed value appears once, on the correct axis, with arrowheads at both ends; no extra text; nothing clipped by the canvas edge. Return one finished square image."""


# --------------------------------------------------------------------------------------
# Optional blind verification (DEMAISON_DIMENSION_VERIFY=1): one small text-only request.
# --------------------------------------------------------------------------------------

def build_dimension_verify_prompt():
    return ("Review the FINAL image (the last image attached) by TRANSCRIBING it. The first image is the ORIGINAL "
            "product photo; the FINAL image should show the same single product with measurement lines and labels "
            "added. You are NOT told which numbers are expected. Read what is actually printed, literally and character "
            "by character, including decimal points or commas and units. Never correct, round, complete or guess.\n"
            "For every measurement label, report the direction of the line it belongs to relative to the product: "
            "\"vertical\" (bottom-to-top height), \"left_right\" (across the product's front), \"front_back\" "
            "(receding depth / breadth), or \"other\".\n"
            "Return JSON only: {\"product_count\": 1, \"products_match_original\": true, "
            "\"labels\": [{\"text\": \"literal label text\", \"line_direction\": \"vertical\"}], "
            "\"other_text\": [\"any other visible text\"], \"lines_without_label\": 0, "
            "\"issues\": [\"anything unusual, e.g. a product that changed\"]}")


_LABEL = re.compile(r'^\s*(\d+(?:[.,]\d+)?)\s*(cm|mm|in|inch|inches|")?\s*\.?\s*$', re.IGNORECASE)
_UNIT = {"cm": "cm", "mm": "mm", "in": "in", "inch": "in", "inches": "in", '"': "in"}


def parse_label(text):
    """-> (Decimal or None, unit or None, used_comma)."""
    match = _LABEL.match(str(text or "").replace(" ", " ").replace(" ", " "))
    if not match:
        return None, None, False
    raw, unit = match.group(1), match.group(2)
    try:
        value = Decimal(raw.replace(",", "."))
    except InvalidOperation:
        return None, None, False
    return value, (_UNIT[unit.lower()] if unit else None), "," in raw


def _clip(value, limit=24):
    return re.sub(r"[^\x20-\x7e]", "?", str(value if value is not None else ""))[:limit]


def compare_single(observed, spec):
    """Exact programmatic comparison of the blind transcription with the seller's values -> issues."""
    if not isinstance(observed, dict) or not isinstance(observed.get("labels"), list):
        return ["The verifier did not return label readings, so the measurements could not be confirmed"]
    issues = []
    if observed.get("product_count") not in (1, "1"):
        issues.append(f"The image shows {observed.get('product_count')} product(s); 1 expected")
    if observed.get("products_match_original") is not True:
        issues.append("The product in the image does not match the original photo")
    extra_lines = observed.get("lines_without_label")
    if extra_lines not in (0, "0", None):
        issues.append(f"{extra_lines} measurement line(s) have no label")
    other = [t for t in (observed.get("other_text") or []) if str(t).strip()]
    if other:
        issues.append("Unexpected text: " + ", ".join(_clip(t) for t in other[:3]))
    seen = []
    for label in observed["labels"]:
        label = label if isinstance(label, dict) else {"text": label}
        value, unit, comma = parse_label(label.get("text"))
        seen.append((str(label.get("text")), value, unit, comma, str(label.get("line_direction") or "")))
    used = set()
    for row in spec:
        axis = row["axis"]
        want_dir = AXIS_DIRECTION[axis]
        hit = None
        # Prefer a label with the right value AND the right direction, then the right value alone.
        for prefer_direction in (True, False):
            for index, (shown, value, unit, comma, direction) in enumerate(seen):
                if index in used or value is None or value != row["value"]:
                    continue
                if prefer_direction and direction != want_dir:
                    continue
                hit = index
                break
            if hit is not None:
                break
        if hit is None:
            issues.append(f'{axis}: "{row["text"]}" is missing')
            continue
        used.add(hit)
        shown, value, unit, comma, direction = seen[hit]
        if comma:
            issues.append(f'{axis}: "{_clip(shown)}" uses a decimal comma')
        if unit != row["unit"]:
            issues.append(f'{axis}: "{_clip(shown)}" has the wrong or missing unit (expected {row["unit"]})')
        same_value_elsewhere = sum(1 for r in spec if r["value"] == row["value"]) > 1
        if direction and direction != want_dir and not same_value_elsewhere:
            issues.append(f'{axis}: "{_clip(shown)}" is drawn on the wrong axis ({_clip(direction, 12)})')
    for index, (shown, *_rest) in enumerate(seen):
        if index not in used:
            issues.append(f'extra or duplicated label "{_clip(shown)}"')
    return issues


def verify_single(client, types, model, reference_part, image_bytes, spec):
    """
    ONE blind transcription request + exact comparison. Never regenerates and never raises.
    -> (status, issues, (input_tokens, output_tokens)) with status passed | failed | unavailable.
    """
    mime = "image/png" if image_bytes[:4] == b"\x89PNG" else "image/jpeg"
    usage = (0, 0)
    try:
        response = client.models.generate_content(
            model=model,
            contents=[types.Content(role="user", parts=[
                reference_part, types.Part.from_bytes(data=image_bytes, mime_type=mime),
                types.Part.from_text(text=build_dimension_verify_prompt())])],
            config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0))
        meta = getattr(response, "usage_metadata", None)
        usage = (int(getattr(meta, "prompt_token_count", 0) or 0), int(getattr(meta, "candidates_token_count", 0) or 0))
        data = json.loads(getattr(response, "text", "") or "")
        if not isinstance(data, dict):
            raise ValueError("not an object")
    except Exception:
        return "unavailable", ["Verification could not be completed; check every measurement before approval"], usage
    problems = compare_single(data, spec)
    return ("passed" if not problems else "failed"), problems, usage
