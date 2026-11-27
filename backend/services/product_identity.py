# DEMAISON_IDENTITY_V5
"""
Shared PRODUCT IDENTITY instructions for every Gemini image category (pure text, no API calls).

Real failures this addresses (V3/V4 outputs): a 4-piece serving set came back with 5 utensils, the serving fork
became a spoon, the flat serving spoon became round, and extra reference angles were drawn as extra products.

The block combines
  * the reference-photo rule: several uploaded photos are views of the SAME product(s), never extra products;
  * the free local product count (product_count.set_block) - exact number, left-to-right order, relative sizes;
  * the seller's own piece names (multi-item list), mapped to the photo order when the count is confirmed;
  * shape-preservation rules that name the typical substitutions explicitly.
"""

import json
import re

MAX_NAMES = 12


def parse_item_names(raw):
    """Seller piece names from a JSON list (or a |, newline or ; separated string) -> clean list (may be empty)."""
    if not raw:
        return []
    names = None
    if isinstance(raw, (list, tuple)):
        names = list(raw)
    else:
        text = str(raw).strip()
        if text.startswith("["):
            try:
                names = json.loads(text)
            except ValueError:
                names = None
        if names is None:
            names = re.split(r"[|\n;]+", text)
    out = []
    for n in names:
        if isinstance(n, dict):
            n = n.get("name", "")
        n = " ".join(str(n or "").split())
        n = re.sub(r"[^\w\s\-/&.,()'+]", "", n)[:40].strip()
        if n:
            out.append(n)
    return out[:MAX_NAMES]


def references_rule(n_refs):
    if n_refs <= 1:
        return ("REFERENCE PHOTOGRAPH\n- The attached photograph is the only source of truth for what the product looks "
                "like. Hidden sides are unknown: do not invent markings, engravings or parts there.")
    return (f"REFERENCE PHOTOGRAPHS ({n_refs} attached)\n"
            f"- All {n_refs} photographs show the SAME real product(s) - different angles, distances or lighting of the "
            "same item or set. Use every one of them to understand the exact shape, material, finish and details.\n"
            "- A second photograph is NEVER an additional product: never multiply the products by the number of photos.\n"
            "- When the photographs differ, the first photograph decides the number of products and their designs.")


SHAPE_RULES = """SHAPE AND IDENTITY (mandatory)
- Every product keeps its exact silhouette, proportions, colours, material, finish, texture, pattern, handle design and number of parts. Do not redesign, simplify, idealise, restyle or "improve" any product.
- Never substitute a product with a similar one: a fork stays a fork with the same number of tines, a flat or angular spoon stays flat and angular, a round ladle stays round and deep, a tapered handle stays tapered, cutwork keeps its exact pattern.
- Never add, omit, merge, duplicate or mirror a product. Never crop a product of the main composition by the image edge."""


def identity_block(count_result=None, item_names=None, n_refs=1, purpose="image"):
    """Full identity section for one prompt."""
    from backend.services.product_count import set_block
    sections = [references_rule(int(n_refs or 1))]
    names = parse_item_names(item_names)
    count_text = set_block(count_result, purpose=purpose) if count_result is not None else ""
    if count_text:
        sections.append(count_text)
    if names:
        confirmed = count_result is not None and count_result.confident and count_result.count == len(names)
        if confirmed:
            order = "; ".join(f"{i} = {n}" for i, n in enumerate(names, 1))
            sections.append(f"SELLER'S PIECE NAMES - EXACTLY {len(names)} PIECES\n"
                            f"- From left to right in the first reference photograph: {order}.\n"
                            "- Each named piece appears exactly once and keeps the exact design it has in the photograph; "
                            "the names describe the pieces, the photograph decides their exact shapes.")
        else:
            sections.append(f"SELLER'S PIECE NAMES ({len(names)} listed)\n- The seller lists these pieces: "
                            + "; ".join(names) + ". Show each listed piece exactly once with the design it has in the "
                            "photographs; never add a piece that is not in the photographs.")
    elif count_result is None:
        sections.append("PRODUCT COUNT\n- Show exactly the products of the first reference photograph - the same number "
                        "of separate products, each exactly once.")
    sections.append(SHAPE_RULES)
    return "\n\n".join(sections)
