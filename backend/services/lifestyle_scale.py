# DEMAISON_LIFESTYLE_SCALE_V4
"""
Lifestyle category: real-world scale control (pure Python + two small Gemini TEXT requests).

PROBLEM
-------
Image models place a product in a room by "looking right", not by measuring. The product is
often drawn too large or too small next to chairs, cups, books or doors, and the old prompt
only appended a vague sentence ("keep believable proportions") that was buried in a long stack
of overlapping lifestyle instructions.

WHAT THIS MODULE DOES
---------------------
  1. parse_dimensions_cm()   seller dimensions -> centimetres (validated, unit aware).
  2. plan_lifestyle_scale()  ONE text-only Gemini request looks at the photos and returns the
                             product type, how it is placed (floor / tabletop / wall ...), a
                             typical size estimate (ONLY used when the seller gave no usable
                             dimensions) and which everyday anchor objects belong in such a scene.
                             Python then does the maths: product size vs. standard-size anchors
                             (seat height, mug, book, door ...) taken from a generic table.
  3. build_lifestyle_prompt() ONE authoritative prompt with explicit size ratios, camera
                             guidance and fidelity rules. It REPLACES the older stacked lifestyle
                             prompts for this category (they contradicted each other).
  4. verify_lifestyle_result() after generation, a second text request estimates the product's
                             apparent real size from the scene and checks product fidelity;
                             Python compares it with the expected size.

LIMITS: a diffusion/image model cannot be forced to a metric scale. This reduces scale errors
substantially (explicit ratios + a verified retry) but is not a guarantee. When the seller gives
no dimensions, the size is an ESTIMATE from the photo and is labelled as such in the logs.
Nothing here is specific to one product.
"""

import json
import os
import re
from io import BytesIO

from backend.services.photo_finish import FINISHING

UNIT_TO_CM = {"cm": 1.0, "mm": 0.1, "in": 2.54, "m": 100.0, "ft": 30.48}
_UNIT_ALIASES = {"inch": "in", "inches": "in", '"': "in", "centimeter": "cm", "centimeters": "cm",
                 "centimetre": "cm", "centimetres": "cm", "millimeter": "mm", "millimeters": "mm",
                 "meter": "m", "meters": "m", "metre": "m", "metres": "m", "feet": "ft", "foot": "ft"}

# Generic everyday objects with typical real sizes in cm (height unless noted).
# Not product-specific; used as scale anchors.
REFERENCE_CM = {
    "armchair seat height": 43, "dining chair seat height": 45, "sofa seat height": 43,
    "sofa back height": 85, "bar stool seat height": 65, "coffee table height": 45,
    "side table height": 55, "dining table height": 75, "desk height": 75,
    "console table height": 80, "bedside table height": 60, "kitchen counter height": 90,
    "mattress top height": 55, "standard interior door height": 200, "door handle height": 100,
    "window sill height": 90, "floor lamp height": 150, "table lamp height": 50,
    "coffee mug height": 9.5, "tea cup height": 6.5, "drinking glass height": 14,
    "hardcover book height": 24, "wine bottle height": 30, "dinner plate diameter": 27,
    "closed laptop width": 33, "potted houseplant height": 60, "framed picture height": 40,
    "standing adult height": 170, "throw pillow width": 45,
}


def _num_text(value):
    raw = str(value or "").strip().replace(",", ".")
    if not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", raw):
        return None
    number = float(raw)
    return number if 0 < number <= 100000 else None


def parse_dimensions_cm(width, height, depth, unit="cm"):
    """-> {"width": cm|None, "height": cm|None, "depth": cm|None, "unit": str}. Never raises."""
    u = str(unit or "cm").strip().lower()
    u = _UNIT_ALIASES.get(u, u)
    if u not in UNIT_TO_CM:
        u = "cm"
    out = {"unit": u}
    for name, value in (("width", width), ("height", height), ("depth", depth)):
        number = _num_text(value)
        out[name] = round(number * UNIT_TO_CM[u], 2) if number is not None else None
    return out


def _fmt_cm(cm):
    return f"{cm:.0f} cm" if cm >= 10 else f"{cm:.1f} cm"


def _clean(text, limit):
    text = re.sub(r"[\x00-\x1f\x7f]", " ", str(text or ""))
    return re.sub(r"\s+", " ", text).strip()[:limit]


PLACEMENTS = ("floor_standing", "tabletop", "wall_mounted", "hanging", "handheld", "wearable", "other")

PLAN_PROMPT = """You are a prop stylist and product-scale expert. The attached photographs show ONE real product (a single SKU).

Tell me, based only on what is visible and on how products of this type are normally sized:
1. "product_type": short name.
2. "placement": exactly one of {placements} (how it is normally used/placed in a room).
3. "estimated_size_cm": {{"width": n, "height": n, "depth": n}} - your best estimate of this product's real overall size in centimetres (it is only used if the seller gave no dimensions).
4. "size_confidence": 0.0-1.0.
5. "settings": up to 3 short descriptions of natural, premium settings suited to THIS product.
6. "anchors": 2 to 4 everyday objects that would naturally appear in such a scene, chosen ONLY from this list: {anchors}.
7. "components": list of the product's visible parts (so none are invented or dropped), max 8 short items.
8. "identity": describe THIS exact product precisely enough that it can be reproduced faithfully, from the photographs only: "structure" (how its parts are assembled, which part is attached where, how many parts), "silhouette" (outline and side profile, including whether it is shallow/flat or deep, and thin or thick rims), "finish" (colours, materials, surface), "distinctive_features" (up to 6 short, specific, must-keep details such as attached components, ornaments, rims, patterns, with where they are), "use_case" (what it is really used for and with what, one short phrase).
9. "props": up to 3 short, real use-case items that belong BESIDE this product in use, or [] when none apply.
10. "contents": what, if anything, this product is DESIGNED to hold when in real use, judged from its form and function only:
   "function": exactly one of {functions};
   "suggestion": the most natural, appropriate contents for THIS product (for example "still water filled about two-thirds", "a single white pillar candle", "a few stems of white tulips", "roasted almonds and dates"), or "" when it should stay empty;
   "placement": "inside", "on" or "around";
   "confidence": 0.0-1.0 that this product is really used to hold exactly that.
   Choose "decorative_only" or "not_a_container" when it is not made to hold anything, and "uncertain" when you are not sure. Never suggest food or drink for a decorative, non-food-safe or non-watertight object.

Return ONLY this JSON:
{{"product_type": "", "placement": "", "estimated_size_cm": {{"width": 0, "height": 0, "depth": 0}}, "size_confidence": 0.0, "settings": [""], "anchors": [""], "components": [""], "identity": {{"structure": "", "silhouette": "", "finish": "", "distinctive_features": [""], "use_case": ""}}, "props": [""], "contents": {{"function": "", "suggestion": "", "placement": "", "confidence": 0.0}}}}"""


# DEMAISON_LIFESTYLE_CONTENTS_V1 ------------------------------------------------------------
CONTENT_FUNCTIONS = ("holds_liquid", "holds_food", "holds_flowers", "holds_candle", "holds_items",
                     "decorative_only", "not_a_container", "uncertain")
HOLDING_FUNCTIONS = ("holds_liquid", "holds_food", "holds_flowers", "holds_candle", "holds_items")
MIN_CONTENTS_CONFIDENCE = 0.6

_WORDS_LIQUID = ("water", "juice", "wine", "tea", "coffee", "milk", "beverage", "drink", "lemonade", "cocktail", "liquid",
                 "soup", "champagne", "beer", "sangria", "smoothie", "punch", "sparkling", "iced", "syrup", "oil")
_WORDS_FOOD = ("fruit", "nut", "almond", "cashew", "pistachio", "date", "cookie", "dates", "biscuit", "bread", "salad", "olive",
               "cheese", "cracker", "snack", "chocolate", "candy", "candies", "sweet", "pasta", "rice", "food", "berr", "grape",
               "fig", "dried", "popcorn", "chip", "dessert", "cake", "pastry", "pastries", "appetizer", "spice", "sugar", "bean",
               "cereal", "granola", "lemon", "lime", "orange", "apple", "mint", "herb", "dip", "hummus", "macaron", "berry", "berries",
               "truffle", "meat", "egg", "honey", "jam", "butter", "sauce")
_WORDS_FLOWER = ("flower", "rose", "tulip", "stem", "eucalyptus", "peony", "peonies", "bloom", "bouquet", "branch", "pampas",
                 "lavender", "orchid", "lily", "lilies", "foliage", "greenery", "hydrangea", "dried grass")
_WORDS_CANDLE = ("candle", "tealight", "tea light", "flame", "lit", "glow", "votive", "wick")
_GARNISH = ("lemon", "lime", "orange", "mint", "ice", "cube", "cubes", "slice", "slices", "berry", "berries", "herb")
_LIQUID_QUALIFIERS = ("cup", "glass", "mug", "bottle", "carafe", "teapot", "decanter", "bean", "leaves", "leaf", "bag",
                      "pod", "capsule", "powder", "ground", "granules", "jar")
_DECORATIVE_TYPES = ("clock", "figurine", "sculpture", "statue", "frame", "mirror", "lamp", "bookend", "wall art",
                     "ornament", "showpiece", "idol", "plaque", "globe", "decor object")
_ALLOWED = {
    "holds_liquid": (_WORDS_LIQUID, _GARNISH),                   # a drink may carry a slice of lemon, mint, ice
    "holds_food": (_WORDS_FOOD,),
    "holds_flowers": (_WORDS_FLOWER, ("water",)),
    "holds_candle": (_WORDS_CANDLE,),
    "holds_items": (_WORDS_FOOD,),                                # a storage jar may hold beans, spices, cookies
}


def _mentions(text, words):
    """Whole-word matching (plural -s/-es, and prefix only for terms of 5+ letters); phrases by substring."""
    low = " ".join(re.findall(r"[a-z]+", str(text).lower()))
    tokens = low.split()
    found = []
    for w in words:
        if " " in w:
            if f" {w} " in f" {low} ":
                found.append(w)
        elif any(t == w or t in (w + "s", w + "es") or (len(w) >= 5 and t.startswith(w)) for t in tokens):
            found.append(w)
    return found


def select_contents(plan):
    """
    Deterministic safety filter for the analysed contents -> (contents dict or None, reason).
    `plan` without a "contents" key (an older analysis) -> (None, "not analysed").
    Rejects anything uncertain, low-confidence, decorative, or with contents that do not fit the function
    (for example a liquid in a non-liquid product, food in a decorative object, a flame outside a candle holder).
    """
    raw = (plan or {}).get("contents")
    if not isinstance(raw, dict):
        return None, "not analysed"
    function, suggestion = raw.get("function", ""), raw.get("suggestion", "")
    if function not in HOLDING_FUNCTIONS:
        return None, f"product is {function.replace('_', ' ') or 'not a container'}"
    if raw.get("confidence", 0.0) < MIN_CONTENTS_CONFIDENCE:
        return None, "use of the product is uncertain"
    if not suggestion:
        return None, "no suitable contents"
    product_type = str((plan or {}).get("product_type", "")).lower()
    if any(word in product_type for word in _DECORATIVE_TYPES):
        return None, f"{product_type} is a decorative object"
    allowed = set(w for group in _ALLOWED[function] for w in group)
    categories = {"liquid": _WORDS_LIQUID, "food": _WORDS_FOOD, "flowers": _WORDS_FLOWER, "candle or flame": _WORDS_CANDLE}
    # A drink word is fine on a tray or in a jar when it is clearly not poured into the product itself
    # ("two cups of tea", "coffee beans", "tea leaves").
    if function in ("holds_food", "holds_items") and _mentions(suggestion, _LIQUID_QUALIFIERS):
        allowed |= set(_WORDS_LIQUID)
    for name, words in categories.items():
        bad = [w for w in _mentions(suggestion, words) if w not in allowed]
        if bad:
            return None, f"{name} contents do not suit a product that {function.replace('_', ' ')}"
    if function != "holds_items" and not _mentions(suggestion, allowed):
        return None, "the suggested contents do not match the product's use"
    placement = raw.get("placement") if raw.get("placement") in ("inside", "on", "around") else "inside"
    return {"function": function, "suggestion": suggestion, "placement": placement}, "ok"


_CONTENT_RULES = {
    "holds_liquid": "The liquid is clear and physically correct: a flat level surface at a realistic fill height (never to the brim), true refraction and transparency, and a few natural condensation details only if it is cold.",
    "holds_food": "The food is fresh, appetising and arranged neatly with natural portions; it stays inside the product's own rim and leaves the rim, edges and decorative details visible.",
    "holds_flowers": "The stems stand naturally in the vessel, in proportion to its real height; any water is clear; foliage never hides the vessel's pattern or shape.",
    "holds_candle": "The candle sits upright and correctly seated in the holder, sized to fit it; a small, calm, realistic flame or warm glow, with nothing flammable touching it and the holder's cutwork or pattern clearly visible.",
    "holds_items": "The items are few, tidy, correctly scaled and clearly separate from the product.",
}


def contents_block(plan):
    """Prompt section for the product's contents, or '' for an older analysis without the field."""
    if not plan:
        return ("\nPRODUCT CONTENTS\nIf it is not clear what the product is used to hold, show it empty and clean; "
                "never put food, liquid or other contents in a product that is not made for them.")
    chosen, reason = select_contents(plan)
    if chosen is None and reason == "not analysed":
        return ""
    if chosen is None:
        return ("\nPRODUCT CONTENTS\nShow the product empty and clean: put nothing inside or on it. Supporting props "
                "stay beside it, never in or on it.")
    features = "; ".join(((plan.get("identity") or {}).get("features") or [])[:4])
    return ("\nPRODUCT CONTENTS (natural, real use)\n"
            f"Show the product in its real use with: {chosen['suggestion']} ({chosen['placement']} the product). "
            + _CONTENT_RULES[chosen["function"]] +
            " Contents are real, correctly scaled to the product's true size and modest in quantity. They never cover or hide "
            "the product's important details" + (f" ({features})" if features else "") + ", never overflow, and never change "
            "the product's shape, size, colour, pattern, material or design - it stays clearly the same product and the hero.")


def _filter_props(plan, props):
    """When the product must stay empty, drop props that would be placed in or on it."""
    chosen, reason = select_contents(plan)
    if chosen is not None or reason == "not analysed":
        return props
    return [p for p in props if not re.search(r"\b(in|inside|on|into|onto|filled|filling)\b", p.lower())]


def parse_plan(text):
    """Validate the model reply. Returns a dict or None."""
    m = re.search(r"\{.*\}", str(text or ""), re.S)
    if not m:
        return None
    try:
        data = json.loads(m.group(0))
    except (json.JSONDecodeError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    placement = _clean(data.get("placement"), 30).lower().replace("-", "_").replace(" ", "_")
    if placement not in PLACEMENTS:
        placement = "other"
    est = {}
    raw_est = data.get("estimated_size_cm")
    for key in ("width", "height", "depth"):
        v = raw_est.get(key) if isinstance(raw_est, dict) else None
        if isinstance(v, (int, float)) and not isinstance(v, bool) and 0.3 <= v <= 1000:
            est[key] = float(v)
    try:
        conf = max(0.0, min(1.0, float(data.get("size_confidence", 0.0))))
    except (TypeError, ValueError):
        conf = 0.0
    anchors = [a for a in (data.get("anchors") or []) if isinstance(a, str) and a in REFERENCE_CM][:4]
    raw_identity = data.get("identity") if isinstance(data.get("identity"), dict) else {}
    identity = {
        "structure": _clean(raw_identity.get("structure"), 240),
        "silhouette": _clean(raw_identity.get("silhouette"), 240),
        "finish": _clean(raw_identity.get("finish"), 160),
        "features": [_clean(f, 110) for f in (raw_identity.get("distinctive_features") or [])
                     if isinstance(f, str) and f.strip()][:6],
        "use_case": _clean(raw_identity.get("use_case"), 120),
    }
    if not any(identity.values()):
        identity = {}
    props = [_clean(p, 80) for p in (data.get("props") or []) if isinstance(p, str) and p.strip()][:3]
    extra = {}
    raw_contents = data.get("contents")
    if isinstance(raw_contents, dict):
        function = _clean(raw_contents.get("function"), 30).lower().replace(" ", "_").replace("-", "_")
        try:
            c_conf = max(0.0, min(1.0, float(raw_contents.get("confidence", 0.0))))
        except (TypeError, ValueError):
            c_conf = 0.0
        extra["contents"] = {
            "function": function if function in CONTENT_FUNCTIONS else "uncertain",
            "suggestion": _clean(raw_contents.get("suggestion"), 120),
            "placement": _clean(raw_contents.get("placement"), 10).lower(),
            "confidence": c_conf,
        }
    return {**extra, 
        "product_type": _clean(data.get("product_type"), 60) or "product",
        "placement": placement,
        "estimated_cm": est,
        "size_confidence": conf,
        "settings": [_clean(s, 80) for s in (data.get("settings") or []) if isinstance(s, str)][:3],
        "anchors": anchors,
        "components": [_clean(c, 50) for c in (data.get("components") or []) if isinstance(c, str)][:8],
        "identity": identity,
        "props": props,
    }


def resolve_size(plan, dims):
    """
    Combine seller dimensions (authoritative) with the estimate (fallback).
    Returns {"cm": {"width","height","depth"} (None where unknown), "source": seller|estimated|unknown,
             "largest": cm or None}
    """
    est = (plan or {}).get("estimated_cm", {}) if plan else {}
    conf = (plan or {}).get("size_confidence", 0.0) if plan else 0.0
    seller = {k: dims.get(k) for k in ("width", "height", "depth")}
    have = {k: v for k, v in seller.items() if v}
    if have:
        sized = dict(seller)
        # Fill the missing axes from the estimate, scaled so the proportions stay consistent.
        ratios = [have[k] / est[k] for k in have if est.get(k)]
        factor = (sum(ratios) / len(ratios)) if ratios else None
        for k in sized:
            if not sized[k] and factor and est.get(k):
                sized[k] = round(est[k] * factor, 1)
        known = [v for v in sized.values() if v]
        return {"cm": sized, "source": "seller", "largest": max(known) if known else None}
    if est and conf >= 0.5:
        return {"cm": {k: est.get(k) for k in ("width", "height", "depth")}, "source": "estimated",
                "largest": max(est.values())}
    return {"cm": {"width": None, "height": None, "depth": None}, "source": "unknown", "largest": None}


def anchor_ratios(size, anchors):
    """Lines such as 'a coffee mug (9.5 cm) is 15 percent of the product's tallest dimension'."""
    lines = []
    largest = size.get("largest")
    if not largest:
        return lines
    for name in anchors:
        ref = REFERENCE_CM[name]
        ratio = largest / ref
        if ratio >= 1.0:
            lines.append(f"- {name} ({_fmt_cm(ref)}): the product's largest dimension is "
                         f"{ratio:.2f}x that, so the product must look {'larger than' if ratio > 1.15 else 'about as large as'} it.")
        else:
            lines.append(f"- {name} ({_fmt_cm(ref)}): it is {1 / ratio:.1f}x the product's largest "
                         f"dimension, so the product must look clearly SMALLER than it.")
    return lines


_CAMERA = {
    "floor_standing": "Eye-level camera about 1.1-1.3 m above the floor, standing 2-3 m away, 35-50 mm equivalent lens, framed so the product fills most of the picture height. The product's base clearly touches the floor with a soft contact shadow and the full product is visible.",
    "tabletop": "Camera about 35-45 cm above the surface and only 45-70 cm from the product, looking slightly down, 50-60 mm equivalent lens, no wide-angle distortion. The product rests on a real table, shelf or counter; a little of the surface edge or furniture may show for context but must never shrink the product in the frame.",
    "wall_mounted": "Camera square-on to the wall at about 1.4 m height, 2.5 m away, 35-50 mm lens. Show furniture beneath or beside it so the size reads correctly.",
    "hanging": "Camera at eye level 2-3 m away, 35-50 mm lens; show the ceiling/wall fixing and nearby furniture for scale.",
    "handheld": "Natural in-use scene with a hand or an everyday surface; 50-85 mm lens, no exaggerated closeness.",
    "wearable": "Natural lifestyle scene on a surface or a person, 50-85 mm lens; keep true size relative to a hand or body part.",
    "other": "Natural eye-level camera, 35-50 mm equivalent lens, 2-3 m away, product fully visible and grounded on a real surface.",
}


# DEMAISON_LIFESTYLE_FIDELITY_V1 ------------------------------------------------------------
# placement -> (target share of the picture, axis it is measured on, "clearly too small" below)
HERO = {
    "tabletop": (0.50, 0.70, "width", 0.38),
    "floor_standing": (0.55, 0.75, "height", 0.30),
    "wall_mounted": (0.35, 0.55, "width", 0.25),
    "hanging": (0.35, 0.55, "height", 0.25),
    "handheld": (0.40, 0.60, "width", 0.30),
    "wearable": (0.40, 0.60, "width", 0.30),
    "other": (0.45, 0.65, "width", 0.35),
}


def lifestyle_retry_enabled():
    """
    Automatic extra paid Lifestyle retry is OFF by default. Set DEMAISON_LIFESTYLE_RETRY=1 to restore
    the previous behaviour (one corrected second image, when the QA review asks for it).
    Warnings are always reported; the person regenerates manually.
    """
    return os.getenv("DEMAISON_LIFESTYLE_RETRY", "0").strip() == "1"


_SMALL_PLACEMENTS = ("tabletop", "handheld", "wearable", "other")
_SMALL_PROPS = (("dinner plate", 27), ("coffee mug", 9), ("hardcover book", 22))


def hero_block(placement, size, anchors=()):
    """Prominence rules. Prominence comes from camera/framing/props, never from enlarging the product."""
    lo, hi, axis, _ = HERO.get(placement, HERO["other"])
    lines = [f"\nHERO PROMINENCE (the product is the main subject, never a small background object)\n"
             f"The product must span about {lo * 100:.0f}-{hi * 100:.0f} percent of the picture's {axis}, sharp, well lit and the first "
             "thing the eye sees. Achieve this with camera position, framing and a few chosen props - NOT by making the "
             "product bigger than its real size next to other objects."]
    largest = (size or {}).get("largest")
    if largest:
        scene_cm = largest / ((lo + hi) / 2)
        lines.append(f"\nAt that framing the picture covers only about {_fmt_cm(scene_cm)} across at the product's distance, "
                     "so every other object must be drawn at its true size on that scale" + (":" if placement in _SMALL_PLACEMENTS else "."))
        if placement in _SMALL_PLACEMENTS:
            for name, ref in _SMALL_PROPS:
                lines.append(f"\n- a {name} ({_fmt_cm(ref)}) would span about {min(ref / scene_cm, 9.99) * 100:.0f} percent of the picture's width"
                             + (" (so show only part of it)" if ref > scene_cm else ""))
            lines.append("\n- furniture (tables, chairs) is much larger than the frame, so only a part of it is visible")
    lines.append("\nUse at most 3 supporting props, each at true real-world size, placed beside or behind the product, partly "
                 "cropped or softly out of focus, never covering or crowding any part of the product. Keep the surface and "
                 "background calm and simple so the product stays the hero.")
    return "".join(lines)


def qa_warning_header(report):
    """ASCII, <=250 chars: problems or advisories still present in the DELIVERED lifestyle image, else ''."""
    if not isinstance(report, dict):
        return ""
    stage = report.get("second") if report.get("final") == "retry_used" and report.get("second") else report.get("first")
    if not isinstance(stage, dict) or not stage.get("checked"):
        return ""
    notes = [str(x) for x in list(stage.get("issues") or []) + list(stage.get("advisory") or []) if x]
    text = "; ".join(notes)
    return re.sub(r"[^\x20-\x7e]", "?", text)[:250]


def build_lifestyle_prompt(note="", plan=None, dims=None, count_block="", identity=""):
    dims = dims or {}
    plan = plan or {}
    size = resolve_size(plan, dims) if (plan or any(dims.get(k) for k in ("width", "height", "depth"))) else \
        {"cm": {}, "source": "unknown", "largest": None}
    placement = plan.get("placement", "other")
    parts = ["""You are a commercial interior and product photographer. The attached photographs show ONE real SKU - a single product or a set of pieces. They are the only source of truth for what it looks like.

TASK
Produce ONE premium, photorealistic, square 1:1 LIFESTYLE photograph of this exact product in a natural, tasteful real-world setting, as an editorial home or lifestyle magazine would shoot it. The product is the clear hero of the picture, shown prominently, and must also obey real-world physical scale. The first attached photograph is the primary identity reference; any others show the same product from other angles."""]

    # ---- product identity (from the one text analysis; skipped when that analysis was unavailable)
    ident = plan.get("identity") or {}
    if ident:
        idl = ["\nPRODUCT IDENTITY (analysed from the photographs - reproduce exactly)"]
        if plan.get("product_type"):
            idl.append(f"\n- Product: {plan['product_type']}")
        if ident.get("structure"):
            idl.append(f"\n- Structure: {ident['structure']}")
        if ident.get("silhouette"):
            idl.append(f"\n- Silhouette and profile: {ident['silhouette']}")
        if ident.get("finish"):
            idl.append(f"\n- Colours, materials and finish: {ident['finish']}")
        if ident.get("features"):
            idl.append("\n- Distinctive features that MUST all be clearly visible: " + "; ".join(ident["features"]))
        if ident.get("use_case"):
            idl.append(f"\n- Real use: {ident['use_case']}")
        parts.append("".join(idl))

    # ---- size block -------------------------------------------------------
    if size["source"] == "seller":
        c = size["cm"]
        txt = ", ".join(f"{n} {_fmt_cm(c[n])}" for n in ("width", "height", "depth") if c.get(n))
        parts.append(f"""
REAL PHYSICAL SIZE (seller-provided, authoritative)
The product measures: {txt}. Treat these as hard physical constraints. Never change the product's size relative to the furniture and props: the room, furniture and props must be sized around it. Make the product prominent through camera position and framing (see HERO PROMINENCE), not by enlarging it.""")
    elif size["source"] == "estimated":
        c = size["cm"]
        txt = ", ".join(f"{n} about {_fmt_cm(c[n])}" for n in ("width", "height", "depth") if c.get(n))
        parts.append(f"""
REAL PHYSICAL SIZE (estimated for this type of product; the seller gave no dimensions)
The product measures roughly: {txt}. Keep it at this everyday size relative to furniture and objects.""")
    else:
        parts.append("""
REAL PHYSICAL SIZE (unknown)
No dimensions are available. Show the product at the ordinary size products of its type have, and use only a few scale-sensitive comparison objects.""")

    ratios = anchor_ratios(size, plan.get("anchors", []))
    if ratios:
        parts.append("\nSCALE RELATIONSHIPS TO RESPECT\n" + "\n".join(ratios) + """
Use ordinary real-world sizes for every other object (chairs, tables, cups, books, plants, doors, people). If any object looks wrong next to the product, the product's size is wrong: fix the scene, never stretch the product.""")

    parts.append(hero_block(placement, size, plan.get("anchors", [])))
    use_props = _filter_props(plan, plan.get("props") or [])
    if use_props:
        parts.append("\nUSE-CASE PROPS (true size, shown the way this product is really used): " + "; ".join(use_props) + ".")
    parts.append("\nCAMERA AND PERSPECTIVE\n" + _CAMERA.get(placement, _CAMERA["other"]) + """
One consistent perspective and horizon for the whole scene; the product sits on the same floor/surface plane as the furniture around it, with correct contact shadows, and light, colour temperature and reflections that match the room.""")

    setting = "; ".join(plan.get("settings", [])[:1])
    parts.append("\nSETTING\nChoose a setting that suits this product's real function" +
                 (f" (for example: {setting})" if setting else "") +
                 ". Calm, premium, uncluttered, soft natural daylight, realistic depth of field. No plain white studio background, no collage, no grid, no borders, no text, no labels, no watermarks.")
    # DEMAISON_LIFESTYLE_V5: photographic realism and colour (real V4 outputs were too golden / cinematic).
    parts.append("\nPHOTOGRAPHIC REALISM\nIt must look like a professional photographer captured the real product in a "
                 "real room: neutral, true-to-life white balance and the product's exact original colours; no heavy yellow, "
                 "orange or teal colour grading, no oversaturated or cinematic background, no glowing haze. Reflections on "
                 "metal, glass or glaze are soft and physically plausible (the surroundings, not artificial streaks). The "
                 "background stays secondary and slightly soft; the product is sharp.")
    parts.append("\nPRODUCT SURFACE FINISH\n" + FINISHING)

    comp = plan.get("components") or []
    parts.append("\nPRODUCT FIDELITY (overrides style)\nKeep the product's exact design, colours, material, finish, proportions, silhouette, number of parts and details" +
                 (f" (visible parts: {', '.join(comp)})" if comp else "") +
                 ". Do not add, remove, resize or redesign any part, pattern, logo or mechanism. Do not invent accessories that are part of the product. Props are separate objects and must not be mistaken for product parts. Copy the outline, the depth profile (do not deepen a shallow piece or flatten a deep one), rim thickness, attached components and the number and position of every ornament from the reference photographs; do not simplify, smooth, regularise or restyle the design.")
    # DEMAISON_LIFESTYLE_CONTENTS_V1: product-specific contents, filtered for safety; empty when uncertain.
    parts.append(contents_block(plan))
    # DEMAISON_IDENTITY_V5: reference photos, exact count, the seller's piece names and shape rules.
    if identity:
        parts.append("\n" + identity)
    # DEMAISON_PRODUCT_COUNT_V1: exact number of products of a set (local detection), when confident.
    elif count_block:
        parts.append("\n" + count_block)
    # DEMAISON_LIFESTYLE_INTEGRITY_V1: count, grounding and placement safeguards (prompt only, no extra request).
    parts.append("\nPRODUCT COUNT AND PLACEMENT\nShow the product exactly once - if it is a set, exactly the pieces shown in the "
                 "reference photographs, no more and no fewer. No second copy, no look-alike, no mirrored duplicate. The product "
                 "rests on (or is mounted to) a real surface with a believable contact shadow; it never floats, hovers, sinks into "
                 "a surface or balances implausibly, and it is placed where such a product is really used. Props and contents never cover "
                 "or hide the product's distinctive parts (heads, tines, edges, cutwork, handles).")
    parts.append("\nOUTPUT\nOne finished full-bleed photograph, square 1:1, product fully visible and clearly the hero.")
    cleaned = " ".join(str(note or "").split())[:600]
    if cleaned:
        parts.append("\nSELLER NOTES (facts only; do not add marketing claims or text to the image): " + cleaned)
    return "".join(parts)


def plan_lifestyle_scale(client, types, ref_parts, model, width="", height="", depth="", unit="cm", note=""):
    """
    ONE text-only Gemini request. Returns {"plan": dict|None, "dims": dict, "size": dict}.
    Never raises; on any failure plan is None and the prompt still uses seller dimensions.
    """
    dims = parse_dimensions_cm(width, height, depth, unit)
    plan = None
    try:
        prompt = PLAN_PROMPT.format(placements=", ".join(PLACEMENTS), anchors="; ".join(REFERENCE_CM),
                                    functions=", ".join(CONTENT_FUNCTIONS))
        if note and note.strip():
            prompt += "\nSeller note (context only): " + _clean(note, 300)
        response = client.models.generate_content(
            model=model,
            contents=[types.Content(role="user",
                                    parts=list(ref_parts) + [types.Part.from_text(text=prompt)])],
            config=types.GenerateContentConfig(response_mime_type="application/json"),
        )
        plan = parse_plan(getattr(response, "text", None))
    except Exception as exc:
        print(f"[MAISON STUDIO] lifestyle scale analysis unavailable ({exc}); using seller dimensions only",
              flush=True)
    size = dict(resolve_size(plan, dims))
    size["identity"] = (plan or {}).get("identity") or {}
    size["placement"] = (plan or {}).get("placement") or "other"
    print(f"[MAISON STUDIO] lifestyle scale plan: type={(plan or {}).get('product_type')!r} "
          f"placement={(plan or {}).get('placement')!r} size_source={size['source']} "
          f"largest_cm={size['largest']} anchors={(plan or {}).get('anchors')}", flush=True)
    return {"plan": plan, "dims": dims, "size": size}


RESULT_PROMPT = """Images 1..{n} are REFERENCE photographs of one real product. The LAST image is a generated lifestyle photograph that must show that product at its true real-world scale.

1. Find the product in the lifestyle photo. Using ordinary sizes of the objects around it (chairs, tables, cups, books, plants, doors, people), estimate the product's LARGEST real dimension in centimetres as it appears in the scene: "apparent_largest_cm".
2. "scene_plausible": are the OTHER objects in the scene plausibly sized relative to each other (no giant cups, doll-sized chairs)?
3. "same_product": does the product match the references in design, colour, material and proportions?
4. "invented_parts": are there parts or components on the product that the references do not have?
5. "white_background": is the scene a plain white/empty studio background instead of a real setting?
6. "product_frame_fraction": the fraction (0.0-1.0) of the picture's width or height (whichever the product spans more) covered by the product's largest visible extent.
7. "missing_features": the expected distinctive features listed below that are NOT clearly visible on the product in the lifestyle photo ([] if all are visible or none are listed).
8. "shape_matches": do the product's outline and depth profile (shallow versus deep, rim thickness, attached parts) match the references?
9. "duplicate_product": does the product (or one of its pieces) appear more times than in the references?
10. "floating": does the product float, hover or lack physical contact with the surface that should support it?
11. "contents_problem": do any contents placed in or on the product hide its distinctive details, look physically impossible, or not suit what the product is for?
12. "surface_artifacts": are there obvious incidental specks, smudges, harsh glare or unnatural smoothing on the product itself? Do not count actual grain, patina, construction marks, or wear.
{expected}
Return ONLY this JSON:
{{"apparent_largest_cm": 0, "scene_plausible": true, "same_product": true, "invented_parts": false, "white_background": false, "product_frame_fraction": 0.0, "missing_features": [], "shape_matches": true, "duplicate_product": false, "floating": false, "contents_problem": false, "surface_artifacts": false, "confidence": 0.0, "notes": "max 25 words"}}"""

SCALE_TOLERANCE = (0.65, 1.55)   # apparent / true size that is still acceptable ("meaningful" mismatch only)
MIN_ACTION_CONFIDENCE = 0.70     # below this the reviewer is too unsure to justify a paid retry


def evaluate_result(data, size):
    """
    Pure function: reviewer answers + expected size -> verdict dict (unit-testable).

    POLICY (V4): a corrected second image is requested ONLY for a meaningful SCALE problem:
      * the product's apparent size is far from its true size, judged only when the SELLER gave
        dimensions (an estimated size compared with an estimated size is noise), or
      * surrounding objects are clearly out of proportion to each other.
    Fidelity observations (different product, invented parts, white background) are recorded as
    `advisory` for the logs but never trigger a paid retry.
    """
    problems, advisory = [], []
    ratio = None
    try:
        conf = max(0.0, min(1.0, float(data.get("confidence", 0.5))))
    except (TypeError, ValueError):
        conf = 0.5
    apparent = data.get("apparent_largest_cm")
    if (size.get("source") == "seller" and size.get("largest") and isinstance(apparent, (int, float))
            and not isinstance(apparent, bool) and apparent > 0):
        ratio = float(apparent) / float(size["largest"])
        lo, hi = SCALE_TOLERANCE
        if ratio > hi:
            problems.append(f"the product looks about {ratio:.1f}x too large for the room (it appears ~{apparent:.0f} cm "
                            f"but is {_fmt_cm(size['largest'])}); shrink it relative to the furniture or enlarge the surroundings")
        elif ratio < lo:
            problems.append(f"the product looks about {1 / ratio:.1f}x too small (it appears ~{apparent:.0f} cm "
                            f"but is {_fmt_cm(size['largest'])}); make it larger relative to the furniture or shrink the surroundings")
    if data.get("scene_plausible") is False:
        problems.append("some surrounding objects have unrealistic sizes relative to the product")
    # DEMAISON_LIFESTYLE_FIDELITY_V1: hero prominence and product-identity checks. Kept in their own list so
    # `problems` stays exactly the original SCALE list and the original scale correction wording is unchanged.
    fidelity = []
    frac = data.get("product_frame_fraction")
    warn_below = HERO.get((size or {}).get("placement") or "other", HERO["other"])[3]
    if isinstance(frac, (int, float)) and not isinstance(frac, bool) and 0 < frac <= 1.0 and frac < warn_below:
        fidelity.append(f"the product fills only about {frac * 100:.0f} percent of the picture; frame it closer so it is "
                        "clearly the hero, without changing its size relative to its surroundings")
    expected_features = ((size or {}).get("identity") or {}).get("features") or []
    missing = [_clean(m, 80) for m in (data.get("missing_features") or []) if isinstance(m, str) and m.strip()][:6]
    if expected_features and missing:
        fidelity.append("these distinctive features are missing or unclear: " + "; ".join(missing))
    if data.get("shape_matches") is False:
        fidelity.append("the product's outline or depth profile differs from the reference")
    # DEMAISON_LIFESTYLE_INTEGRITY_V1: reported like the other fidelity points (never a paid retry by default).
    if data.get("duplicate_product") is True:
        fidelity.append("the product appears more than once; show it exactly once")
    if data.get("floating") is True:
        fidelity.append("the product is not resting naturally on its surface; ground it with a real contact shadow")
    if data.get("contents_problem") is True:
        fidelity.append("the contents hide the product's details or do not suit it; show fewer, correct contents or none")
    if data.get("surface_artifacts") is True:
        fidelity.append("the product surface has obvious photographic artifacts; remove incidental marks and glare "
                        "while keeping its genuine surface texture")
    for key, text in (("same_product", "product may differ from the reference"),
                      ("invented_parts", "product may have parts not in the reference"),
                      ("white_background", "plain white background")):
        if (key == "same_product" and data.get(key) is False) or (key != "same_product" and data.get(key) is True):
            advisory.append(text)
    issues = problems + fidelity
    passed = not issues or conf < MIN_ACTION_CONFIDENCE
    correction = ""
    if issues:
        if problems and fidelity:
            scope = ("Change ONLY the apparent size relationship between the product and its surroundings, together "
                     "with the framing and product-fidelity points listed above. ")
        elif problems:
            scope = "Change ONLY the apparent size relationship between the product and its surroundings. "
        else:
            scope = "Change ONLY the framing and product-fidelity points listed above. "
        if fidelity:
            scope += ("Restore any missing feature exactly as it appears in the reference photographs; do not "
                      "redesign, simplify or add anything. ")
        correction = ("CORRECTION FROM QUALITY REVIEW OF THE PREVIOUS ATTEMPT: " + "; ".join(issues) + ". " + scope +
                      "Keep the product's shape, colour, material, design and proportions exactly as in the "
                      "reference photographs, and keep the same premium photographic look and setting.")
    return {"passed": passed, "ratio": None if ratio is None else round(ratio, 2),
            "issues": issues, "advisory": advisory, "correction": correction, "confidence": conf}


def verify_lifestyle_result(client, types, model, ref_parts, generated_image, size):
    """Text-only Gemini request + pure evaluation. Never raises."""
    try:
        buf = BytesIO()
        im = generated_image.convert("RGB")
        im.thumbnail((1280, 1280))
        im.save(buf, "JPEG", quality=90)
        expected = ""
        if size.get("largest"):
            expected = (f"(For information only: the true size is about {_fmt_cm(size['largest'])}. "
                        "Do NOT copy this number; estimate from the picture alone.)\n")
        features = (size.get("identity") or {}).get("features") or []
        if features:
            expected += "Expected distinctive features of the product: " + "; ".join(features) + ".\n"
        parts = list(ref_parts)[:3] + [types.Part.from_bytes(data=buf.getvalue(), mime_type="image/jpeg"),
                                       types.Part.from_text(text=RESULT_PROMPT.format(
                                           n=len(list(ref_parts)[:3]), expected=expected))]
        response = client.models.generate_content(
            model=model, contents=[types.Content(role="user", parts=parts)],
            config=types.GenerateContentConfig(response_mime_type="application/json"),
        )
        m = re.search(r"\{.*\}", str(getattr(response, "text", "") or ""), re.S)
        data = json.loads(m.group(0)) if m else None
        if not isinstance(data, dict):
            return {"passed": True, "issues": [], "correction": "", "ratio": None, "checked": False}
        verdict = evaluate_result(data, size)
        verdict["checked"] = True
        if not lifestyle_retry_enabled():
            # No correction text -> run_quality_gate() reports the problems but spends no second paid image.
            verdict["correction"] = ""
        else:
            verdict["retry_opt_in"] = True        # the seller explicitly enabled DEMAISON_LIFESTYLE_RETRY=1
        return verdict
    except Exception as exc:
        print(f"[MAISON STUDIO] lifestyle result check unavailable ({exc})", flush=True)
        return {"passed": True, "issues": [], "correction": "", "ratio": None, "checked": False}
