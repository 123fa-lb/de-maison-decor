# DEMAISON_MULTI_CLOSEUP_V5
"""
Detect sets from the references and build the grouped close-up prompt.

The seller's references (bronze twisted-handle and silver hammered-handle serving sets) show what is wanted: not a
zoom of one piece, but a professional COMBINED close-up of several original pieces lying diagonally and parallel,
the important portions (spoon bowls, fork tines, the handles and their texture) filling the frame, handles allowed
to run out of the frame, on a clean white / light neutral background with true metallic reflections, no graphics.

The approach is generalised by category (keywords from the seller's notes / piece names):
  utensils, candle holders, bowls & platters, vases, other decor sets.
References with separate visible pieces can go straight to one Gemini image request.
"""

import re

from backend.services.photo_finish import FINISHING, STUDIO_BACKDROP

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


def count_reference_products(ref_parts, note="", set_count=0):
    """Look for co-visible pieces without adding counts across different photos."""
    from backend.services import memory_guard, product_count

    first = None
    with memory_guard.heavy_section("product-count"):
        for part in ref_parts:
            data = getattr(getattr(part, "inline_data", None), "data", None)
            if not data:
                continue
            result = product_count.analyse(data, note, stated_count=set_count, allow_cropped=True)
            if first is None:
                first = result
            if result.is_set or result.cropped_set:
                return result
    return first


def is_multi(count_result=None, item_names=None, set_count=0):
    try:
        stated = int(set_count or 0)
    except (TypeError, ValueError):
        stated = 0
    if stated >= 2 or len(item_names or []) >= 2:
        return True
    return bool(count_result is not None and (
        count_result.is_set or count_result.cropped_set or count_result.seller_count >= 2
    ))


def build_multi_closeup_prompt(note="", count_result=None, item_names=None, n_refs=1, category=None, *,
                               has_crop=False, visible_items=0):
    from backend.services.product_identity import parse_item_names, references_rule
    names = parse_item_names(item_names)
    cat = category if category in ARRANGE else category_of(note, item_names)
    sections = [
        "You are a professional product photographer shooting ONE premium, photorealistic, square 1:1 CLOSE-UP "
        "photograph of a SET of real products. The attached photographs are the only source of truth for every piece.",
        "WHAT THIS IMAGE IS\n- A combined close-up of SEVERAL ORIGINAL PIECES of the set together - NOT a zoom into one "
        "single product and NOT a full catalogue shot of the whole set.\n- " + ARRANGE[cat] + "\n- The camera is close: "
        "the important portions fill the frame - " + FOCUS[cat] + ".\n- Frame tightly enough that at least one piece "
        "extends beyond the frame. The camera must not zoom out to include complete bodies or handles. Keep each "
        "featured detail sharp. Use the reference set to choose the pieces for this composition; open space around "
        "every complete piece would be a catalogue shot. Establish the crop before rendering. For cutlery, put the "
        "bowls, tines and their handle joins in the diagonal close-up. Crop long handle ends out of the square so the "
        "working ends and true finish can be inspected at a large scale.",
        "PHOTOGRAPHY\n- Soft professional studio light and sufficient depth of field for all featured pieces.\n- Realistic material "
        "rendering: true metallic reflections and highlights, real glaze, glass or wood behaviour; the original colours "
        "and finish exactly (bronze stays bronze, silver stays silver, gold stays gold) - neutral white balance, no "
        "colour grading.",
        references_rule(n_refs),
        "ACCURACY\n- Show only pieces that exist in the set, each with its exact real design (same bowl shape, tine count, "
        "handle twist, hammering, engraving or cutwork). Never invent a piece, a texture, an engraving or a pattern "
        "that is not visible in the photographs, and never show two copies of a piece that exists only once.",
        "NO GRAPHICS\n- No text, labels, logos, arrows, lines, circles, insets, borders or icons. One single photograph, "
        "not a collage.",
        "STUDIO BACKDROP\n" + STUDIO_BACKDROP,
        "SURFACE FINISH\n" + FINISHING,
    ]
    if has_crop:
        sections.insert(1, "FRAMING REFERENCE: the attached image is a real tight crop. Use its scale and the "
                        "visible details. Bodies and handles already outside this crop should stay out of frame.")
    if names:
        sections.append("REAL SET PIECES (identity reference): " + "; ".join(names) + ".")
    elif count_result is not None and count_result.is_set:
        count = count_result.count
        sections.append(f"The reference set has {count} separate pieces.")
        if count <= 4:
            sections.append("Include a recognizable portion of each piece, even when part of it is cropped.")
    elif count_result is not None and count_result.cropped_set and count_result.count <= 4:
        sections.append("Include each distinct piece recognizable in the cropped reference. Keep visible details sharp "
                        "and let the parts already off frame stay off frame.")
    elif 2 <= visible_items <= 4:
        sections.append(f"Show recognizable portions of all {visible_items} real pieces without zooming out.")
    cleaned = " ".join(str(note or "").split())[:400]
    if cleaned:
        sections.append("SELLER NOTES (facts only, never shown as text): " + cleaned)
    return "\n\n".join(sections)


def build_auto_closeup_prompt(note="", n_refs=1):
    """Let image generation resolve the type when no earlier evidence was conclusive."""
    from backend.services.product_identity import references_rule

    sections = [
        "Produce one tightly framed 1:1 studio close-up from the uploaded reference photographs.",
        references_rule(n_refs),
        "First inspect the references for separately identifiable products visible together. Treat attached parts, "
        "reflections and additional views of the same item as one product.",
        "If the photos show a set, make a combined macro of several real pieces together. For cutlery, arrange "
        "the pieces diagonally and roughly parallel, keep the bowls, tines and textured handle sections sharp, "
        "and let the long handles continue beyond the frame. Keep the original material and finish of each piece.",
        "If the photos show one item, make a tight macro of its distinctive texture, finish or construction detail. "
        "Focus on a real feature of the product itself, with surrounding product extending out of frame.",
        STUDIO_BACKDROP,
        FINISHING,
        "Keep the original product details and colors. Avoid invented or duplicated products, graphics, borders and collage layouts.",
    ]
    cleaned = " ".join(str(note or "").split())[:400]
    if cleaned:
        sections.append("SELLER NOTES (facts only, never shown as text): " + cleaned)
    return "\n\n".join(sections)
