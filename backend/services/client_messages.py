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
GENERATION_FAILED = "Image generation failed. Please try again."
BUSY = "The server is busy finishing another image. Please try again in a moment."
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
    """-> (state, message). Append client-safe advisories only for ready images."""
    if state not in STATES:
        state = "review"
    if state == "review":
        return state, ""
    if state == "failed":
        return state, GENERATION_FAILED
    base = message if message and is_client_safe(message) else READY
    extra = [advisory for advisory in advisories if advisory and is_client_safe(advisory)]
    return state, " ".join([base] + extra)


def headers(state, message):
    headers = {"X-DeMaison-Review": state}
    if message:
        headers["X-DeMaison-Client-Message"] = re.sub(r"[^\x20-\x7e]", "", message)[:240]
    return headers
