"""Resolve server-only Gemini settings and keep provider errors out of client messages."""
import logging
import os
from email.utils import parsedate_to_datetime
from time import sleep, time

DEFAULT_IMAGE_MODEL = "gemini-2.5-flash-image"
DEFAULT_WHITE_IMAGE_MODEL = "gemini-3.1-flash-image"
DEFAULT_ANALYSIS_MODEL = "gemini-3.5-flash-lite"
MAX_RETRY_DELAY = 15
log = logging.getLogger(__name__)


class NoImageError(ValueError):
    pass


def configured_key():
    return os.getenv("GEMINI_API_KEY", "").strip() or os.getenv("GOOGLE_API_KEY", "").strip()


def image_model(category=None):
    if category == "white":
        return os.getenv("GEMINI_WHITE_IMAGE_MODEL", "").strip() or DEFAULT_WHITE_IMAGE_MODEL
    return os.getenv("GEMINI_IMAGE_MODEL", "").strip() or DEFAULT_IMAGE_MODEL


def white_image_size(model):
    size = os.getenv("DEMAISON_WHITE_IMAGE_SIZE", "2K").strip().upper()
    if model.removeprefix("models/") == DEFAULT_WHITE_IMAGE_MODEL:
        return size if size in ("1K", "2K", "4K") else "2K"
    return ""


def analysis_model():
    configured = os.getenv("GEMINI_ANALYSIS_MODEL", "").strip()
    # Google routes this retired alias to Flash-Lite. Name the billed model directly.
    if not configured or configured.removeprefix("models/") == "gemini-2.5-flash":
        return DEFAULT_ANALYSIS_MODEL
    return configured


def connect(key):
    from google import genai
    from google.genai import types

    return genai.Client(vertexai=False, api_key=key, http_options=types.HttpOptions(
        timeout=70000,
        retry_options=types.HttpRetryOptions(attempts=1),
    ))


def _retry_delay(exc):
    if exc.code not in (429, 503):
        return None

    headers = getattr(exc.response, "headers", {})
    retry_after = headers.get("Retry-After")
    if retry_after is not None:
        try:
            return float(retry_after)
        except ValueError:
            try:
                return max(0, parsedate_to_datetime(retry_after).timestamp() - time())
            except (ValueError, OverflowError):
                return None

    payload = exc.details if isinstance(exc.details, dict) else {}
    error = payload.get("error", payload)
    details = error.get("details") if isinstance(error, dict) else None
    for detail in details or ():
        if isinstance(detail, dict) and detail.get("@type") == "type.googleapis.com/google.rpc.RetryInfo":
            duration = detail.get("retryDelay", "")
            if isinstance(duration, str) and duration.endswith("s"):
                try:
                    return float(duration[:-1])
                except ValueError:
                    return None
    return 2 if exc.code == 503 else None


def generate_content(models, *, model, contents, config):
    """Retry an explicit, temporary provider rejection once, with both attempts visible to the caller."""
    from google.genai.errors import APIError

    request = {"model": model, "contents": contents, "config": config}
    try:
        return models.generate_content(**request)
    except APIError as exc:
        delay = _retry_delay(exc)
        if delay is None or not 0 <= delay <= MAX_RETRY_DELAY:
            raise
        log.info("Retrying Gemini request once after HTTP %s", exc.code)
        sleep(delay)
        return models.generate_content(**request)


generate_image = generate_content


def first_image_bytes(response):
    for candidate in response.candidates or []:
        if not candidate.content:
            continue
        for part in candidate.content.parts or []:
            inline = part.inline_data
            if not part.thought and inline and inline.data and (inline.mime_type or "").startswith("image/"):
                return inline.data
    return None


def error_summary(exc):
    code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    return f"{type(exc).__name__} ({code})" if isinstance(code, int) else type(exc).__name__


def output_token_count(meta):
    if meta is None:
        return None
    count = getattr(meta, "response_token_count", None)
    return count if count is not None else getattr(meta, "candidates_token_count", None)
