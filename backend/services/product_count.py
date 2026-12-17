# DEMAISON_PRODUCT_COUNT_V1
"""
FREE, local product-count analysis of the first reference photo (no Gemini request).

Used by the Infographic and Lifestyle prompts so a multi-product set (2 serving utensils, 3 candle
holders, 4 cutlery pieces ...) is described to Gemini with its exact number of products, their order
and their relative sizes - and so an uncertain count is FLAGGED instead of guessed.

It reuses the existing multi-item segmentation (rembg cut-out + connected pieces, the same code as the
multi-item "Preview piece numbers"), so no new dependency is introduced.

A count is only reported as CONFIDENT when:
  * the photo has a clean light background (a studio/catalogue photo, not a lifestyle scene),
  * no piece touches the photo edge (nothing cropped),
  * no detected piece is so small that it might be a fragment or a loose part,
  * the seller notes do not state a different number ("set of 3", "4 pcs", "4-piece" ...).
Otherwise the result is "uncertain": the prompt then tells Gemini to keep exactly the products of the
reference photo, and the response carries a warning so the seller checks the count.

Never raises.
"""

import re
from dataclasses import dataclass, field
from io import BytesIO

SMALL_PIECE_FRACTION = 0.04     # a piece below 4% of the largest one may be a fragment -> uncertain
MERGED_SOLIDITY = 0.55          # single shape: filled area / convex-hull area below this may be several products
VERY_LOW_SOLIDITY = 0.30        # in a set: this hollow AND less solid than the others is suspicious
MERGED_AREA_RATIO = 1.7         # in a set: a shape this much bigger than the others ...
MERGED_SOLIDITY_RATIO = 0.85    # ... and clearly less solid than them looks like touching products
EDGE_MARGIN = 0.004             # fraction of the image size counted as "touching the edge"
MAX_COUNT = 12

_WORDS = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
          "pair": 2, "trio": 3}
_SET_PATTERNS = (
    r"\bset\s+of\s+(\d{1,2}|two|three|four|five|six|seven|eight|nine|ten)\b",
    r"\b(\d{1,2})\s*(?:pcs|pieces|piece|pc)\b",
    r"\b(\d{1,2})\s*-\s*piece\b",
    r"\b(pair|trio)\b",
)


@dataclass
class CountResult:
    count: int = 0                       # 0 = unknown
    confident: bool = False
    reason: str = ""
    pieces: list = field(default_factory=list)   # left->right: {"box": [l,t,r,b] 0..1, "rel_height", "rel_width"}
    seller_count: int = 0
    cropped_set: bool = False          # clear separate pieces, some cut off by the frame

    @property
    def is_set(self):
        return self.confident and self.count >= 2


def seller_count(note):
    """Product count stated in the seller notes ("set of 3", "4 pcs", "4-piece", "pair"), or 0."""
    text = str(note or "").lower()
    for pattern in _SET_PATTERNS:
        match = re.search(pattern, text)
        if match:
            token = match.group(1)
            value = _WORDS.get(token) if not token.isdigit() else int(token)
            if value and 1 <= value <= MAX_COUNT:
                return value
    return 0


def _light_background(rgb):
    import numpy as np
    arr = np.asarray(rgb.convert("L"))
    h, w = arr.shape
    band = max(2, int(0.03 * min(h, w)))
    ring = np.concatenate([arr[:band].ravel(), arr[-band:].ravel(), arr[:, :band].ravel(), arr[:, -band:].ravel()])
    return float(np.median(ring)) >= 225 and float((ring >= 200).mean()) >= 0.85


def _stated(stated_count, note):
    try:
        value = int(str(stated_count).strip() or 0)
    except (TypeError, ValueError):
        value = 0
    return value if 1 <= value <= MAX_COUNT else seller_count(note)


def _merged_suspects(infos):
    """
    Indices of shapes that look like several touching products.
    DEMAISON_PRODUCT_COUNT_V2 (real evidence): a ladle or spoon with a long thin handle fills only ~60% of its
    convex hull, so the old absolute rule (solidity < 0.55) called a single serving utensil "several touching
    products" whenever the cut-out handle came out slightly thinner. In a set, a merged shape is an OUTLIER:
    much bigger AND clearly less solid than the other pieces. A single shape keeps the absolute rule.
    """
    import numpy as np
    out = []
    for k, info in enumerate(infos):
        others = [o for j, o in enumerate(infos) if j != k]
        if not others:
            if info["solidity"] < MERGED_SOLIDITY:
                out.append(k)
            continue
        med_area = float(np.median([o["area"] for o in others]))
        med_sol = float(np.median([o["solidity"] for o in others]))
        less_solid = info["solidity"] < MERGED_SOLIDITY_RATIO * med_sol
        # Equally hollow pieces are evidence of SIMILAR products (a cutlery set), not of merged ones.
        if less_solid and (info["area"] > MERGED_AREA_RATIO * med_area or info["solidity"] < VERY_LOW_SOLIDITY):
            out.append(k)
            continue
        # Two products lying side by side: about as LONG as one piece but much more area. (A genuinely bigger
        # product - a larger candle holder, a platter - is also longer, so it is not flagged.)
        if "long" in info and all("long" in o for o in others):
            med_long = float(np.median([o["long"] for o in others]))
            if info["area"] > MERGED_AREA_RATIO * med_area and info["long"] < 1.3 * med_long:
                out.append(k)
    return out


def analyse(image_bytes, note="", segmenter=None, stated_count=0, *, allow_cropped=False):
    """
    -> CountResult. Local only; never raises.
    stated_count: number of items the seller entered elsewhere (e.g. the multi-item list), 0 = unknown;
    otherwise a number in the notes ("set of 4") is used.
    allow_cropped: preserve evidence of a set for close-ups while leaving its exact count unconfirmed.
    """
    stated = _stated(stated_count, note)
    try:
        from PIL import Image, ImageOps
        from backend.services import multi_item_dimensions as mid
        with Image.open(BytesIO(image_bytes)) as src:
            if src.width * src.height > 50_000_000:
                return CountResult(reason="image too large to analyse", seller_count=stated)
            from backend.services.memory_guard import draft
            image = ImageOps.exif_transpose(draft(src, 1200, always=True)).convert("RGB")
        image.thumbnail((1200, 1200))
        if not _light_background(image):
            return CountResult(reason="the reference photo is not on a plain light background", seller_count=stated)
        if segmenter is not None:
            rgba = segmenter(image)
        else:
            from backend.services.dimension_local import CutoutUnavailable, cutout, threshold_cutout
            try:
                rgba, _ = cutout(image)
            except CutoutUnavailable:
                if not allow_cropped:
                    raise
                # Cropped pieces can cross the stricter cut-out border while the wider border is still light.
                rgba = threshold_cutout(image)
        pieces, _, _ = mid.detect_pieces(rgba)
        # DEMAISON_TOUCHING_SPLIT_V4: the seller's item count says more products than separate shapes were found;
        # touching products are separated along their narrow contact - accepted only if EXACTLY that count results.
        split_done = False
        if stated and len(pieces) < stated and hasattr(mid, "split_touching"):
            pieces, split_done = mid.split_touching(pieces, stated)
    except Exception as exc:                         # rembg missing, unreadable image, nothing detected ...
        return CountResult(reason=f"automatic product detection unavailable ({type(exc).__name__})", seller_count=stated)

    import numpy as np
    h, w = pieces[0].mask.shape
    biggest = max(p.area for p in pieces)
    import cv2
    infos = []
    for p in pieces:
        ys, xs = np.nonzero(p.mask)
        contours, _ = cv2.findContours(p.mask.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        filled = sum(cv2.contourArea(c) for c in contours)            # holes (openwork) count as product
        hull = cv2.contourArea(cv2.convexHull(np.vstack(contours))) if contours else 0.0
        (_, _), (rw, rh), _ = cv2.minAreaRect(np.stack([xs, ys], 1).astype(np.float32))
        infos.append({"area": p.area, "box": [xs.min() / w, ys.min() / h, (xs.max() + 1) / w, (ys.max() + 1) / h],
                      "cx": float(xs.mean()), "solidity": (filled / hull) if hull else 1.0,
                      "elongation": max(rw, rh) / max(min(rw, rh), 1.0), "long": max(rw, rh)})
    infos.sort(key=lambda i: i["cx"])
    tallest = max(i["box"][3] - i["box"][1] for i in infos)
    widest = max(i["box"][2] - i["box"][0] for i in infos)
    largest = max(max(i["box"][3] - i["box"][1], i["box"][2] - i["box"][0]) for i in infos)
    out = [{"box": [round(v, 3) for v in i["box"]],
            "rel_height": round((i["box"][3] - i["box"][1]) / tallest, 2),
            "rel_width": round((i["box"][2] - i["box"][0]) / widest, 2),
            "rel_size": round(max(i["box"][3] - i["box"][1], i["box"][2] - i["box"][0]) / largest, 2),
            "elongation": round(i["elongation"], 2)} for i in infos]
    result = CountResult(count=len(pieces), pieces=out, seller_count=stated)
    if len(pieces) > MAX_COUNT:
        result.reason = f"{len(pieces)} separate shapes were found, which is more than a product set normally has"
        return result
    if any(i["area"] < SMALL_PIECE_FRACTION * biggest for i in infos):
        result.reason = "a very small separate piece was found (it may be a fragment or a loose part)"
        return result
    if _merged_suspects(infos) and stated != len(pieces):
        result.reason = "one shape looks like several touching or overlapping products"
        return result
    if any(b[0] <= EDGE_MARGIN or b[1] <= EDGE_MARGIN or b[2] >= 1 - EDGE_MARGIN or b[3] >= 1 - EDGE_MARGIN
           for b in (i["box"] for i in out)):
        result.reason = "a product touches the photo edge (it may be cropped)"
        result.cropped_set = allow_cropped and result.count >= 2 and stated in (0, result.count)
        return result
    if stated and stated != len(pieces):
        result.reason = (f"the seller notes say {stated} but {len(pieces)} separate product(s) were detected "
                         "(touching products are detected as one)")
        return result
    result.confident = True
    result.reason = ("detected on a plain background and matches the seller's item count" if stated == len(pieces)
                     else "detected on a plain background")
    if split_done:
        result.reason += " (touching products separated along their contact line)"
    return result


def size_word(rel):
    if rel >= 0.95:
        return "one of the largest"
    if rel >= 0.75:
        return "slightly smaller"
    if rel >= 0.45:
        return "clearly smaller"
    return "much smaller"


def set_block(result, purpose="image"):
    """Prompt text describing the product set (or the uncertainty). Empty for a confident single product."""
    if result.confident and result.count == 1:
        return ("PRODUCT COUNT\nThe reference photo shows exactly ONE product. Show exactly one, never a second copy, "
                "look-alike or reflection-as-copy.")
    if result.is_set:
        n = result.count
        order = []
        for index, piece in enumerate(result.pieces, 1):
            order.append(f"product {index}: {size_word(piece['rel_size'])} (its longest side about "
                         f"{round(piece['rel_size'] * 100)}% of the largest product's; height about "
                         f"{round(piece['rel_height'] * 100)}% of the tallest)")
        return (f"PRODUCT SET - EXACTLY {n} PRODUCTS (mandatory)\n"
                f"The first reference photo shows a set of exactly {n} separate products. Seen from left to right in that "
                f"photo: " + "; ".join(order) + ".\n"
                f"- The {purpose} must show ALL {n} products, each exactly once, each with its own exact shape, size, "
                "colour, material and details. Never drop, merge, replace, swap the designs of, or duplicate a product.\n"
                "- Keep their true relative heights and sizes. Products that are different in the photo stay different; "
                "products that are identical stay identical.\n"
                f"- Arrange all {n} together as one grouped set so every one is fully visible and clearly countable "
                "(slight overlap is allowed only if every product's silhouette stays readable).")
    return ("PRODUCT COUNT (could not be confirmed automatically)\n"
            "Show exactly the same products as the first reference photo - the same number of separate products, each "
            "exactly once, each with its own design. Never add, remove, merge or duplicate a product.")


def warning(result):
    """Short seller-facing warning when the count is uncertain, else ''."""
    if result.confident:
        return ""
    return ("Product count not confirmed automatically (" + result.reason + "); check that every product of the set "
            "is shown exactly once")[:220]
