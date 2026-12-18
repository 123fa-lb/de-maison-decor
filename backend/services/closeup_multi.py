"""Detect sets and frame a close-up around their visible details."""

from backend.services.photo_finish import FINISHING, STUDIO_BACKDROP

GROUP_FRAMING = (
    "Choose complementary details actually visible on several pieces. Bring them close together so the details "
    "fill the frame. For long, slender pieces, use staggered parallel diagonals and allow long ends to exit the "
    "frame. For upright pieces, stagger them in depth. For wide pieces that can overlap, use a slight offset. "
    "Use the arrangement that suits the actual objects and keeps the selected details visible. Keep relative scale "
    "and include a recognizable portion of each piece in sets of two to four. Let the remaining bodies continue "
    "out of frame. A fully visible set surrounded by empty space is a catalogue view."
    " Reference style for sets: several recognisable pieces together in tight, intentional framing, for example "
    "three or four serving spoons laid in parallel diagonals with their bowls overlapping slightly and their "
    "patterned handles running out of the frame, on a clean light studio backdrop, so the material and the "
    "design details (twisted or hammered handles, finials, rims) are easy to inspect."
)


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


def build_multi_closeup_prompt(note="", count_result=None, item_names=None, n_refs=1, *,
                               has_crop=False, visible_items=0, feature_description=""):
    from backend.services.product_identity import parse_item_names, references_rule
    names = parse_item_names(item_names)
    sections = [
        "You are a professional product photographer shooting ONE premium, photorealistic, square 1:1 CLOSE-UP "
        "photograph of a SET of real products. The attached photographs are the only source of truth for every piece.",
        "FRAME THE REAL SET\n" + GROUP_FRAMING,
        "PHOTOGRAPHY\n- Soft professional studio light and sufficient depth of field for all featured pieces.\n- Realistic material "
        "rendering: true metallic reflections and highlights, real glaze, glass or wood behaviour; the original colours "
        "and finish exactly (bronze stays bronze, silver stays silver, gold stays gold) - neutral white balance, no "
        "colour grading.",
        references_rule(n_refs),
        "ACCURACY\n- Show only pieces that exist in the set, each with its exact real geometry, materials and details. "
        "Never invent a piece, a texture, an engraving or a pattern "
        "that is not visible in the photographs, and never show two copies of a piece that exists only once.",
        "NO GRAPHICS\n- No text, labels, logos, arrows, lines, circles, insets, borders or icons. One single photograph, "
        "not a collage.",
        "STUDIO BACKDROP\n" + STUDIO_BACKDROP,
        "SURFACE FINISH\n" + FINISHING,
    ]
    if has_crop:
        sections.insert(1, "FRAMING REFERENCE: the attached image is a real tight crop. Use its scale and the "
                        "visible details. Bodies and handles already outside this crop should stay out of frame.")
    if feature_description:
        sections.append("DETAILS OBSERVED IN THE REFERENCES\n" + feature_description)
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
        "If the photos show a set, make a combined macro of several real pieces together. " + GROUP_FRAMING,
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
