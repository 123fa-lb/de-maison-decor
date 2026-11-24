
import json
import re
from io import BytesIO
from PIL import Image
from google.genai import types


def _image_part(image):
    buf = BytesIO()
    image.convert("RGB").save(buf, format="JPEG", quality=95)
    return types.Part.from_bytes(
        data=buf.getvalue(),
        mime_type="image/jpeg",
    )


def _parse_json(text):
    text = (text or "").strip()
    try:
        return json.loads(text)
    except Exception:
        match = re.search(r"\{[\s\S]*\}", text)
        if not match:
            return None
        try:
            return json.loads(match.group(0))
        except Exception:
            return None


def _valid_point(value):
    return (
        isinstance(value, list)
        and len(value) == 2
        and all(
            isinstance(v, (int, float))
            and not isinstance(v, bool)
            and 0 <= v <= 1000
            for v in value
        )
    )


def analyze_connectors(client, image, model="gemini-2.5-flash"):
    prompt = """
You are inspecting ONE finished premium e-commerce infographic.

The image has a main hero product and circular detail callouts.

Your job is visual correspondence verification, NOT image generation.

Identify each actual circular detail callout and determine which
visible physical feature of the main hero product it magnifies.

This must work for ANY product category.

Return normalized 0-1000 coordinates relative to the WHOLE image.

For each confirmed match:
- circle_point: point on the LEFT EDGE of the actual detail circle.
- hero_point: exact matching visible feature on the HERO product.
- feature: concise visual description.
- confidence: number from 0 to 1.

Do not connect a circle to an approximately similar feature.
Do not match text, background objects, props or decorative icons.
Do not invent invisible parts or coordinates.
Do not return uncertain matches.
A feature must be clearly recognizable in both locations.

Return JSON only:
{
  "matches": [
    {
      "feature": "visible feature description",
      "circle_point": [800, 250],
      "hero_point": [400, 300],
      "confidence": 0.95
    }
  ]
}

The example coordinates above are illustrative only.
Analyze the actual supplied image.
"""

    response = client.models.generate_content(
        model=model,
        contents=[
            types.Content(
                role="user",
                parts=[
                    _image_part(image),
                    types.Part.from_text(text=prompt),
                ],
            )
        ],
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            temperature=0,
        ),
    )

    data = _parse_json(getattr(response, "text", ""))
    if not isinstance(data, dict):
        return []

    matches = []
    for item in data.get("matches", []):
        if not isinstance(item, dict):
            continue

        confidence = item.get("confidence", 0)
        if (
            isinstance(confidence, (int, float))
            and not isinstance(confidence, bool)
            and confidence >= 0.85
            and _valid_point(item.get("circle_point"))
            and _valid_point(item.get("hero_point"))
        ):
            matches.append({
                "feature": str(item.get("feature", ""))[:100],
                "circle_point": item["circle_point"],
                "hero_point": item["hero_point"],
            })

    return matches[:3]


def edit_connectors(
    client,
    image,
    matches,
    model="gemini-2.5-flash-image",
):
    if not matches:
        return image

    instructions = json.dumps(matches, ensure_ascii=False)

    prompt = f"""
Edit the supplied finished premium infographic.

Perform ONLY the requested connector correction:
Add elegant, thin, visible connector lines between each actual
detail circle and the EXACT SAME visible physical feature on
the hero product.

Treat each connector as an independent visual correspondence task.
Before drawing a line, compare the detail crop against the hero.
Its endpoint MUST lie inside the matching physical feature,
not on a nearby support, surface, edge, or unrelated component.
Do not shift endpoints to create parallel or evenly spaced lines.
If a correspondence is uncertain, omit that line.
Never invent extra connectors.

The verified matches are:
{instructions}

Coordinates are normalized from 0 to 1000 across the entire image.

For every match, connect circle_point to hero_point.
The line must terminate precisely on the matching physical feature.

Do not invent any additional connectors.
Do not connect to background objects or decorative elements.
Do not draw arrows for unspecified callouts.

ABSOLUTELY PRESERVE:
- Original product geometry, colors, textures and details.
- Original photographic background and lighting.
- All existing typography, words and captions.
- All circular detail crops and their positions.
- Original premium editorial composition.
- Original image aspect ratio.

No redesign, no extra text, no new objects.
Return ONE finished edited infographic image.
"""

    response = client.models.generate_content(
        model=model,
        contents=[
            types.Content(
                role="user",
                parts=[
                    _image_part(image),
                    types.Part.from_text(text=prompt),
                ],
            )
        ],
        config=types.GenerateContentConfig(
            response_modalities=["IMAGE", "TEXT"],
        ),
    )

    for candidate in response.candidates or []:
        content = getattr(candidate, "content", None)
        if not content:
            continue
        for part in content.parts or []:
            inline = getattr(part, "inline_data", None)
            if inline is not None and getattr(inline, "data", None):
                return Image.open(
                    BytesIO(inline.data)
                ).convert("RGB")

    return image




# DEMAISON_GEMINI_REPAIR_V3
def fix_infographic_arrows(
    client,
    image,
    vision_model="gemini-2.5-flash",
    image_model="gemini-2.5-flash-image",
):
    original = image.copy()

    matches = analyze_connectors(
        client,
        original,
        model=vision_model,
    )

    # DEMAISON_ARROW_DEBUG_V1
    print(
        "[ARROW DEBUG] Vision matches:",
        matches,
        flush=True,
    )

    if not matches:
        return original, {
            "status": "no_confident_matches",
            "matched": 0,
        }

    candidate = edit_connectors(
        client,
        original,
        matches,
        model=image_model,
    )

    review = verify_arrows(
        client,
        candidate,
        model=vision_model,
    )

    # DEMAISON_MISSING_ARROW_INTEGRATION_V1
    print(
        "[ARROW DEBUG] First verification:",
        review,
        flush=True,
    )

    if review["all_correct"]:
        try:
            repaired = repair_missing_connectors(
                client,
                candidate,
                image_model=image_model,
            )

            repaired_review = verify_arrows(
                client,
                repaired,
                model=vision_model,
            )

            if (
                repaired_review["all_correct"]
                and repaired_review.get("visible_connectors", 0)
                >= review.get("visible_connectors", 0)
            ):
                return repaired, {
                    "status": "verified_with_missing_arrow_repair",
                    "matched": len(matches),
                    "review": repaired_review,
                }

        except Exception as exc:
            print(
                "[MAISON INFOGRAPHIC] Missing-arrow repair skipped:",
                exc,
                flush=True,
            )

        return candidate, {
            "status": "verified",
            "matched": len(matches),
            "review": review,
        }

    print(
        "[MAISON INFOGRAPHIC] Initial connectors failed verification:",
        review,
        flush=True,
    )

    # One targeted Gemini repair attempt.
    # Never return a rejected edited candidate.
    repaired_matches = analyze_connectors(
        client,
        original,
        model=vision_model,
    )

    if repaired_matches:
        repaired = edit_connectors(
            client,
            original,
            repaired_matches,
            model=image_model,
        )

        repaired_review = verify_arrows(
            client,
            repaired,
            model=vision_model,
        )

        if repaired_review["all_correct"]:
            return repaired, {
                "status": "verified_after_retry",
                "matched": len(repaired_matches),
                "review": repaired_review,
            }

    return original, {
        "status": "verification_failed",
        "matched": len(matches),
        "review": review,
    }


# DEMAISON_ARROW_VERIFY_V2
def verify_arrows(client, image, model="gemini-2.5-flash"):
    prompt = """
Inspect this finished e-commerce product infographic.

Check every visible connector line between a circular detail
callout and the main hero product.

For EACH line:
1. Identify the physical feature inside its detail circle.
2. Identify the exact physical feature at its hero endpoint.
3. Decide whether these are the SAME physical feature.

A line pointing to a nearby unrelated part is WRONG.
A clock detail pointing to a support is WRONG.
A material detail pointing to an unrelated component is WRONG.
These examples are illustrative only; inspect ANY product.

Count every actual circular product-detail callout.

For each callout:
- Determine whether it has a visible connector to the hero product.
- Verify that the connector terminates at the SAME physical feature.
- Count missing connectors separately from incorrect connectors.

Return JSON only:
{
  "all_correct": false,
  "detail_circles": 3,
  "visible_connectors": 2,
  "missing_connectors": 1,
  "incorrect_connectors": 0,
  "issues": ["Describe missing or incorrect connections"]
}

Set all_correct to true ONLY when:
- Every detail circle has exactly one visible connector.
- Every connector points to its corresponding hero feature.
- No connector points to an unrelated feature.
- No matching feature is ambiguous.

If any connector is missing, wrong or ambiguous, reject the image.
"""

    response = client.models.generate_content(
        model=model,
        contents=[
            types.Content(
                role="user",
                parts=[
                    _image_part(image),
                    types.Part.from_text(text=prompt),
                ],
            )
        ],
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            temperature=0,
        ),
    )

    data = _parse_json(getattr(response, "text", ""))
    if not isinstance(data, dict):
        return {
            "all_correct": False,
            "issues": ["Verification response unavailable"],
        }

    count = data.get("visible_connectors", 0)
    circles = data.get("detail_circles", 0)
    missing = data.get("missing_connectors", 0)
    wrong = data.get("incorrect_connectors", 0)

    approved = (
        data.get("all_correct") is True
        and type(circles) is int
        and circles > 0
        and type(count) is int
        and count == circles
        and type(missing) is int
        and missing == 0
        and type(wrong) is int
        and wrong == 0
    )

    return {
        "all_correct": approved,
        "detail_circles": circles,
        "visible_connectors": count,
        "missing_connectors": missing,
        "incorrect_connectors": wrong,
        "issues": data.get("issues", []),
    }


# DEMAISON_MISSING_CONNECTOR_REPAIR_V1
def repair_missing_connectors(
    client,
    image,
    image_model="gemini-2.5-flash-image",
):
    prompt = """
Inspect this premium product infographic.

Preserve every existing correct connector line.

Find circular detail callouts that have NO connector line.

For each unconnected callout:
- Identify the actual physical feature shown inside its circle.
- Locate the SAME visible feature on the main hero product.
- Add ONE elegant thin connector between those locations.
- If the matching feature is not visibly identifiable, leave
  that callout unconnected rather than guessing.

Do not modify any existing connector.
Do not move any callout.
Do not alter typography, product, background, lighting,
colors, textures, captions or composition.
Do not add new objects or extra text.

This instruction must work for ANY product category.
Return ONE finished premium infographic image.
"""

    response = client.models.generate_content(
        model=image_model,
        contents=[
            types.Content(
                role="user",
                parts=[
                    _image_part(image),
                    types.Part.from_text(text=prompt),
                ],
            )
        ],
        config=types.GenerateContentConfig(
            response_modalities=["IMAGE", "TEXT"],
        ),
    )

    for candidate in response.candidates or []:
        content = getattr(candidate, "content", None)
        if not content:
            continue

        for part in content.parts or []:
            inline = getattr(part, "inline_data", None)
            if inline is not None and getattr(inline, "data", None):
                return Image.open(
                    BytesIO(inline.data)
                ).convert("RGB")

    return image
