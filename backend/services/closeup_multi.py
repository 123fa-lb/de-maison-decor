# DEMAISON_MULTI_CLOSEUP_V5
"""
Multi-product close-up (sets): ONE Gemini image request, no analysis request (pure functions here).

The seller's references (bronze twisted-handle and silver hammered-handle serving sets) show what is wanted: not a
zoom of one piece, but a professional COMBINED close-up of several original pieces lying diagonally and parallel,
the important portions (spoon bowls, fork tines, the handles and their texture) filling the frame, handles allowed
to run out of the frame, on a clean white / light neutral background with true metallic reflections, no graphics.

The approach is generalised by category (keywords from the seller's notes / piece names):
  utensils, candle holders, bowls & platters, vases, other decor sets.
The existing single-product close-up (feature analysis + crop) is unchanged and still used for single products.
"""

import re

CATEGORIES = {
    "utensils": ("spoon", "fork", "ladle", "server", "serving", "cutlery", "flatware", "tong", "tongs", "knife",
                 "spatula", "skimmer", "utensil", "cake server", "salad"),
    "candle": ("candle", "votive", "tealight", "tea light", "lantern", "candelabra"),
    "bowl": ("bowl", "platter", "plate", "tray", "dish", "charger", "coaster"),
    "vase": ("vase", "planter", "pot", "jar", "urn", "bottle", "carafe", "jug"),
}

FOCUS = {
    "utensils": ("the working ends and handles together: the spoon bowls, the fork tines, the ladle's bowl, the necks "
                 "where they join the handles, and the handle surfaces with their real texture (engraving, hammered "
                 "facets, twisted or ribbed sections, two-tone collars, polished or brushed finish)"),
    "candle": ("the cutwork or perforated pattern, the rims, the surface finish and the edges, seen across two or "
               "three of the holders at once"),
    "bowl": ("the rims, the inner and outer surface texture, any pattern, glaze, hammering or inlay and the edge "
             "profile, seen across two or three pieces that overlap slightly"),
    "vase": ("the surface details, the craftsmanship, the neck and lip shapes and the finish, seen across two or "
             "three pieces"),
    "generic": ("the details that make this set special - its textures, patterns, edges, joints and finish - seen "
                "across several pieces at once"),
}

ARRANGE = {
    "utensils": ("Arrange three or four of the real pieces (all of them when the set has four or fewer) parallel and "
                 "DIAGONALLY across the frame, slightly staggered, working ends towards one side, as in a premium "
                 "flatware catalogue."),
    "candle": "Group two or three of the real holders close together, slightly overlapping in depth, filling the frame.",
    "bowl": "Overlap two or three of the real pieces diagonally so their rims and surfaces fill the frame.",
    "vase": "Place two or three of the real pieces close together, slightly staggered, filling the frame.",
    "generic": "Arrange two to four of the real pieces close together diagonally so their details fill the frame.",
}


def category_of(note="", item_names=None):
    text = " ".join([str(note or "")] + [str(n) for n in (item_names or [])]).lower()
    for cat, words in CATEGORIES.items():
        if any(re.search(r"\b" + re.escape(w) + r"s?\b", text) for w in words):
            return cat
    return "generic"


def is_multi(count_result=None, item_names=None, set_count=0):
    try:
        stated = int(set_count or 0)
    except (TypeError, ValueError):
        stated = 0
    if stated >= 2 or len(item_names or []) >= 2:
        return True
    return bool(count_result is not None and count_result.confident and count_result.count >= 2)


def build_multi_closeup_prompt(note="", count_result=None, item_names=None, n_refs=1, category=None):
    from backend.services.product_identity import parse_item_names, references_rule
    names = parse_item_names(item_names)
    cat = category or category_of(note, item_names)
    sections = [
        "You are a professional product photographer shooting ONE premium, photorealistic, square 1:1 CLOSE-UP "
        "photograph of a SET of real products. The attached photographs are the only source of truth for every piece.",
        "WHAT THIS IMAGE IS\n- A combined close-up of SEVERAL ORIGINAL PIECES of the set together - NOT a zoom into one "
        "single product and NOT a full catalogue shot of the whole set.\n- " + ARRANGE[cat] + "\n- The camera is close: "
        "the important portions fill the frame - " + FOCUS[cat] + ".\n- Frame tightly enough that at least one piece "
        "extends beyond the frame. Keep each featured detail sharp and fully visible. Use the reference set to choose "
        "the pieces for this composition; open space around every complete piece would be a catalogue shot.",
        "PHOTOGRAPHY\n- Clean pure white or very light neutral seamless background, soft professional studio light, a "
        "gentle natural shadow, shallow but sufficient depth of field so the key details are crisp.\n- Realistic material "
        "rendering: true metallic reflections and highlights, real glaze, glass or wood behaviour; the original colours "
        "and finish exactly (bronze stays bronze, silver stays silver, gold stays gold) - neutral white balance, no "
        "colour grading.",
        references_rule(n_refs),
        "ACCURACY\n- Show only pieces that exist in the set, each with its exact real design (same bowl shape, tine count, "
        "handle twist, hammering, engraving or cutwork). Never invent a piece, a texture, an engraving or a pattern "
        "that is not visible in the photographs, and never show two copies of a piece that exists only once.",
        "NO GRAPHICS\n- No text, labels, logos, arrows, lines, circles, insets, borders or icons. One single photograph, "
        "not a collage.",
    ]
    if names:
        sections.append("REAL SET PIECES (identity reference): " + "; ".join(names) + ".")
    elif count_result is not None and count_result.confident:
        sections.append(f"The reference set has {count_result.count} separate pieces.")
    cleaned = " ".join(str(note or "").split())[:400]
    if cleaned:
        sections.append("SELLER NOTES (facts only, never shown as text): " + cleaned)
    return "\n\n".join(sections)
