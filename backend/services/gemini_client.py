"""Resolve server-only Gemini settings and keep provider errors out of client messages."""
import os

DEFAULT_IMAGE_MODEL = "gemini-2.5-flash-image"


def configured_key():
    return os.getenv("GEMINI_API_KEY", "").strip() or os.getenv("GOOGLE_API_KEY", "").strip()


def image_model():
    return os.getenv("GEMINI_IMAGE_MODEL", "").strip() or DEFAULT_IMAGE_MODEL


def connect(key):
    from google import genai
    from google.genai import types

    return genai.Client(api_key=key, http_options=types.HttpOptions(
        timeout=70000,
        retry_options=types.HttpRetryOptions(attempts=1),
    ))


def error_summary(exc):
    code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    return f"{type(exc).__name__} ({code})" if isinstance(code, int) else type(exc).__name__


def output_token_count(meta):
    if meta is None:
        return None
    count = getattr(meta, "response_token_count", None)
    return count if count is not None else getattr(meta, "candidates_token_count", None)
