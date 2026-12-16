# DEMAISON_CLIENT_MESSAGES_V5
"""
Professional, client-facing status messages (no provider names, model names or implementation details).
Technical diagnostics stay in the backend log.

Three review states, sent as X-DeMaison-Review + X-DeMaison-Client-Message:
  ready    the image was created and every check that applies passed, or no check applies   -> approval allowed
  review   created, but a check could not be performed or advises a closer look              -> approval allowed
  failed   a deterministic check FAILED (e.g. a measurement audit)                           -> approval unavailable

"Not performed" is never reported as "failed": an image is only blocked by an actual failed check.
"""

import re

READY = "Image created successfully. Ready for review."
REVIEW = "Manual review recommended. Please check product details and image quality."
NOT_VERIFIED = "Product details could not be verified. Please review the image."
FAILED = "Quality check unsuccessful. Approval unavailable."
WHITE_RENDERER_UNAVAILABLE = "Local white-angle rendering is unavailable. Please try again in a moment."
GENERATION_FAILED = "Image generation could not be completed. Please try again."
BUSY = "The server is busy finishing another image. Please try again in a moment."
NOT_CONFIGURED = "Image generation is not available right now. Please contact the administrator."
PLAIN_BACKGROUND = ("This photo could not be prepared automatically. Please use a product photo on a plain light "
                    "background and try again.")
TOUCHING_SEPARATED = "Some products touched in the photo and were separated automatically. Please check the piece numbers."

STATES = ("ready", "review", "failed")

_FORBIDDEN = re.compile(r"gemini|google|openai|\bai\b|model|onnx|rembg|segment|pixel|restor|cut-?out|prompt|token|"
                        r"api|ollama|flux|exception|traceback", re.I)


def is_client_safe(text):
    """True when the text names no provider, model or implementation detail."""
    return not _FORBIDDEN.search(str(text or ""))


def status(state, message=None, advisories=()):
    """-> (state, message). Advisories (already client-safe sentences) are appended for 'ready'/'review'."""
    if state not in STATES:
        state = "review"
    base = message or {"ready": READY, "review": REVIEW, "failed": FAILED}[state]
    extra = [a for a in advisories if a and is_client_safe(a)]
    text = " ".join([base] + extra)
    if not is_client_safe(text):
        text = {"ready": READY, "review": REVIEW, "failed": FAILED}[state]
    return state, text


def headers(state, message):
    ascii_msg = re.sub(r"[^\x20-\x7e]", "", message)[:240]
    return {"X-DeMaison-Review": state, "X-DeMaison-Client-Message": ascii_msg}
