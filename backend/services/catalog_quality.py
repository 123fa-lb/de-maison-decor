"""Check generated catalog images against the seller's actual references before delivery."""

import json
import unicodedata
from functools import partial
from io import BytesIO

import numpy as np
from PIL import Image, ImageOps

from backend.services import gemini_client, memory_guard, white_views
from backend.services.closeup_crop import is_uncropped_white_set, reframe_white_set
from backend.services.generation_qa import run_quality_gate
from backend.services.photo_finish import polish_jpeg


_IDENTITY = (
    "Visible product identity matches the original photographs: same design, shapes, proportions, colors, finish, "
    "parts, and distinct pieces. Look closely at handles, caps, decorations and attachments. A new viewing angle "
    "can reveal a documented surface without changing the design. In a macro, parts outside the frame are allowed."
)
_FINISH = ("The image has clean, even commercial lighting and crisp natural finish. Reject obvious temporary dirt, "
           "fingerprints, dust, isolated artificial spots, smearing, sharpening halos or blown-out glare. Keep actual "
           "grain, patina, engraved marks and real product characteristics.")
_CHECKS = {
    "white": {
        "identity": _IDENTITY + " The complete identifiable product or set is visible, with safety margins and "
                                "no added, swapped or missing pieces. Reject invented major features.",
        "view": "The camera shows the requested perspective appropriate for this product. Use a clean pure white "
                "background and remove the reference room, props and text. Do not require exact degrees.",
        "distinct": "Compare the camera position against the earlier studio outputs. Visible surface, depth or "
                    "elevation should change. Repositioning, cropping, mirroring and lighting changes alone do not count.",
        "finish": _FINISH,
    },
    "closeup": {
        "identity": _IDENTITY,
        "framing": "This is an inspection-level close-up of real details. Reject a catalogue view showing complete "
                   "items with empty margins around them. Details fill the frame and are sharp. Exact product "
                   "features remain recognizable. It is fine for bodies or handles to continue off the edge.",
        "group": "A single product has one clear detail. A set close-up shows recognizable detail from several real "
                 "pieces together, from all pieces in a set of two to four. Do not count reflections or attached parts.",
        "background": "Every visible backdrop area is clean seamless white or near-white with a faint photo shadow. "
                      "Reject a visible room, counter seam, furniture, packaging, or unrelated staging props, even "
                      "when they appeared in the original. If the product fills the view with no backdrop, this passes.",
        "finish": _FINISH,
    },
    "infographic": {
        "identity": _IDENTITY + " Count the full products in the hero and reject full duplicates in detail insets.",
        "spelling": "Read the actual letters in every heading, caption and label. Reject misspellings, missing "
                    "letters, broken words, illegible text or text clipping. Do not mentally correct what you read.",
        "copy": "If seller wording is supplied, it is rendered verbatim, with only typography and line breaks "
                "changed. No extra editorial wording is present. Without seller wording, use short readable labels.",
        "claims": "Every statement is supported by a visible feature or by an explicit seller fact. Features like "
                  "wireless charging, exact materials, dimensions, or performance need explicit seller confirmation. "
                  "Reject a shape term or side count contradicted by the visible geometry of the original.",
        "layout": "Detail insets show real partial features only. There are no arrows, leader lines or connectors.",
        "finish": _FINISH + " Apply this to the depicted product in both the hero and the detail insets.",
    },
}

_CORRECTIONS = {
    "identity": "Match the original product exactly, including the original parts, number of pieces and finishes.",
    "view": "Move the camera to the requested perspective and use a white backdrop.",
    "distinct": "Choose a visibly different camera position with physical depth and elevation, matching the target.",
    "framing": "Move much closer until the real featured details fill the frame and product bodies extend beyond it.",
    "group": "Use the actual number of products and show clear detail from multiple pieces when photographing a set.",
    "background": "Replace the whole room and staging with seamless white. Take any unrelated display props out of the shot.",
    "finish": "Use soft, even studio light and remove visible dust, specks, smudges and artificial marks while preserving real texture.",
    "spelling": "Use fewer and larger letters and copy the permitted wording letter by letter. Proofread every label.",
    "copy": "Copy the supplied wording exactly with no added claims or editorial text.",
    "claims": "Use only visible features and explicitly provided seller facts. Remove unsupported claims.",
    "layout": "Use real partial feature insets without connectors, arrows or copies of the full product.",
}


def comparison_part(types, data):
    """A small prior White result for viewpoint comparison."""
    with Image.open(BytesIO(data)) as source:
        if source.width * source.height > 17_000_000:
            raise ValueError("White comparison image exceeds its pixel limit")
        image = ImageOps.exif_transpose(memory_guard.draft(source, 768, always=True)).convert("RGB")
    image.thumbnail((768, 768))
    buf = BytesIO()
    image.save(buf, "JPEG", quality=88)
    return types.Part.from_bytes(data=buf.getvalue(), mime_type="image/jpeg")


def _near_duplicate(candidate, comparisons):
    # Compare the foreground as well as the canvas so a shared white backdrop cannot dominate the score.
    def sample(image):
        return np.asarray(ImageOps.pad(image.convert("RGB"), (128, 128), color="white"), dtype=np.int16)

    current = sample(candidate)
    for part in comparisons:
        with Image.open(BytesIO(part.inline_data.data)) as other:
            previous = sample(other)
        foreground = np.minimum(current, previous).min(axis=2) < 225
        if foreground.sum() >= 80 and np.abs(current - previous)[foreground].mean() < 3:
            return True
    return False


def _normalized_copy(value):
    text = unicodedata.normalize("NFKC", value).casefold()
    return " ".join(text.translate(str.maketrans("‘’“”–—", "''\"\"--")).split())


def _review(client, types, category, originals, candidate, comparisons, context, wording, set_expected):
    checks = _CHECKS[category].copy()
    if category == "white" and not comparisons:
        del checks["distinct"]
    if category == "white" and _near_duplicate(candidate, comparisons):
        return {"checked": True, "passed": False, "issues": ["distinct"], "correction": _CORRECTIONS["distinct"]}
    if category == "closeup" and set_expected and is_uncropped_white_set(candidate):
        return {"checked": True, "passed": False, "issues": ["framing"], "correction": _CORRECTIONS["framing"]}

    sections = [
        f"Independently review a finished {category} image for a product catalogue.",
        f"The first {len(originals)} images are the seller's original photos. The last image is the candidate.",
    ]
    if comparisons:
        sections.append(f"The next {len(comparisons)} images after the originals are prior White outputs. Compare "
                        "their viewpoints only. Never trust them for product identity or facts.")
    sections.extend(f"{key}: {criterion}" for key, criterion in checks.items())
    if context:
        sections.append(context)
    sections.append("For each check separately, return pass if it satisfies the rule, fail only for a convincing "
                    "visible defect, or uncertain if it is ambiguous or the photographs cannot establish it. "
                    "Uncertain checks must not hide a separate confirmed defect. Return JSON only.")
    buf = BytesIO()
    candidate.thumbnail((1600, 1600))
    candidate.save(buf, "JPEG", quality=94)
    dispositions = ("pass", "fail", "uncertain")
    properties = {field: {"type": "string", "enum": list(dispositions)} for field in checks}
    if category == "infographic":
        sections.append("Also return visible_text: a verbatim transcription of all editorial text in reading order, "
                        "including mistakes. Exclude index numbers used as layout markers and lettering physically "
                        "on the product. Do not silently restore letters or copy them from the seller wording.")
        properties["visible_text"] = {"type": "string"}
    response = gemini_client.generate_content(
        client.models,
        model=gemini_client.analysis_model(),
        contents=[types.Content(role="user", parts=[
            *originals, *comparisons, types.Part.from_bytes(data=buf.getvalue(), mime_type="image/jpeg"),
            types.Part.from_text(text="\n".join(sections)),
        ])],
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_json_schema={"type": "object", "required": list(properties), "properties": properties},
        ),
    )
    verdict = json.loads(response.text or "null")
    if not isinstance(verdict, dict) or any(verdict.get(field) not in dispositions for field in checks):
        return {"checked": False, "passed": False, "issues": ["invalid_review"]}
    if category == "infographic":
        visible_text = verdict.get("visible_text")
        if verdict["spelling"] == "pass" and (not isinstance(visible_text, str) or not visible_text.strip()):
            verdict["spelling"] = "uncertain"
        if wording and verdict["copy"] == "pass":
            if verdict["spelling"] == "uncertain" or not isinstance(visible_text, str):
                verdict["copy"] = "uncertain"
            elif _normalized_copy(visible_text) != _normalized_copy(wording):
                verdict["copy"] = "fail"
    issues = [key for key in checks if verdict[key] == "fail"]
    uncertain = [key for key in checks if verdict[key] == "uncertain"]
    if not issues and uncertain:
        return {"checked": False, "passed": False, "issues": ["uncertain_review"], "advisory": uncertain}
    return {"checked": True, "passed": not issues, "issues": issues,
            "correction": " ".join(_CORRECTIONS[key] for key in issues)}


def check_generated(label, client, types, model, config, parts, result_bytes, response, *, category,
                    originals, comparisons=(), variation=1, set_expected=False, feature="", wording="", note=""):
    """Return the image and review status. Withhold a candidate only for a confirmed defect."""
    context = ""
    wording = wording.strip()[:600]
    if category == "white":
        title, _, position = white_views.ANGLES[variation]
        context = f"Requested White angle {variation}, {title}: {position}."
    elif category == "closeup" and set_expected:
        context = "The seller references show a set. Require a grouped close-up of its pieces."
    elif category == "closeup" and feature:
        context = f"The intended real feature is {feature}. Check that the image is a close-up of that feature."
    elif category == "infographic":
        context = (f"Seller wording to compare character by character: {wording or '(none)'}\n"
                   f"Seller notes to use as the only source for non-visible facts: {note.strip()[:600] or '(none)'}")

    finish = polish_jpeg if category == "closeup" else None
    if category == "closeup" and set_expected:
        finish = partial(polish_jpeg, reframe=reframe_white_set)
    if finish is not None:
        result_bytes = finish(result_bytes)
    result, _, report, _ = run_quality_gate(
        label, client, types, model, config, parts, result_bytes, response,
        lambda candidate: _review(client, types, category, originals, candidate, comparisons, context, wording, set_expected),
        require_pass=True, prepare_retry=finish,
    )
    if report["final"] in ("accepted", "retry_used"):
        return result, "passed"
    first_review = report["first"] or {}
    if first_review.get("checked") and not first_review.get("passed"):
        return None, "rejected"
    return result, "unavailable"
