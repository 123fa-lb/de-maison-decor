"""Gemini image requests. One request = one paid image. Nothing here retries automatically.

Batch requests cost half the standard price and usually finish in minutes (Google allows up to 24 hours)."""
import os
import time
import uuid
from io import BytesIO

from PIL import Image, ImageDraw, ImageOps

# Own setting name, so an older GEMINI_IMAGE_MODEL left on the server cannot switch the model (and its price).
MODEL = os.getenv("STUDIO_IMAGE_MODEL", "gemini-nano-banana-3").strip()
BUSY = (500, 502, 503, 504)  # Google was busy: nothing is charged, so one more try is safe
# Google list prices in USD, checked December 2026: https://ai.google.dev/gemini-api/docs/pricing
IMAGE_PRICE = {"1K": 0.0336, "2K": 0.0504, "4K": 0.113}
INPUT_PER_M, TEXT_PER_M, IMAGE_PER_M = 1.50, 7.50, 30.00
BATCH = 0.5
RETRY_WAIT = float(os.getenv("RETRY_WAIT", "15"))
_demo_jobs, _cached = {}, None


class AIError(Exception):
    """stop=True means every further request would fail the same way (key, billing or quota)."""

    def __init__(self, message, stop=False, cost=0.0):
        super().__init__(message)
        self.stop, self.cost = stop, cost


def api_key():
    return os.getenv("GEMINI_API_KEY", "").strip()


def demo_mode():
    return os.getenv("DEMO_MODE", "0") == "1"


def _client():
    """One shared client; a client that is thrown away closes its connection mid-request."""
    global _cached
    if _cached and _cached[0] == api_key():
        return _cached[1]
    if not api_key():
        raise AIError("The AI key is not set on the server. Ask the admin to add it.", stop=True)
    from google import genai
    from google.genai import types
    _cached = (api_key(), genai.Client(api_key=api_key(), http_options=types.HttpOptions(
        timeout=300_000, retry_options=types.HttpRetryOptions(attempts=1))))
    return _cached[1]


def _request(prompt, images, size):
    from google.genai import types
    parts = [types.Part.from_text(text=prompt)]
    for im in images:
        buf = BytesIO()
        im.convert("RGB").save(buf, "JPEG", quality=90)
        parts.append(types.Part.from_bytes(data=buf.getvalue(), mime_type="image/jpeg"))
    config = types.GenerateContentConfig(response_modalities=["IMAGE"],
                                         image_config=types.ImageConfig(aspect_ratio="1:1", image_size=size))
    return [types.Content(role="user", parts=parts)], config


def cost(usage, size, batch):
    """USD for one reply, from the tokens Gemini reports; list price if it reports none."""
    factor = BATCH if batch else 1
    if not usage:
        return IMAGE_PRICE[size] * factor
    image = sum(d.token_count or 0 for d in (usage.candidates_tokens_details or [])
                if str(getattr(d.modality, "value", d.modality)).upper() == "IMAGE")
    picture = image * IMAGE_PER_M / 1e6 if image else IMAGE_PRICE[size]
    text = max(0, (usage.candidates_token_count or 0) - image) + (usage.thoughts_token_count or 0)
    return (picture + text * TEXT_PER_M / 1e6 + (usage.prompt_token_count or 0) * INPUT_PER_M / 1e6) * factor


def _picture(response):
    for cand in response.candidates or []:
        for part in (cand.content.parts if cand.content else None) or []:
            if part.inline_data and part.inline_data.data:
                return Image.open(BytesIO(part.inline_data.data)).convert("RGB")
    return None


def _explain(exc):
    code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    print(f"[gemini] {type(exc).__name__} {code}: {exc}", flush=True)
    text = str(exc).lower()
    if code in (400, 401) and "api key" in text:
        return AIError("The AI server did not accept the key. Ask the admin to check it.", stop=True)
    known = {402: "AI credit is finished. Add balance in the AI account billing.",
             403: "The AI key has no access to image making. Check billing in the AI account.",
             404: f"The model {MODEL} is not available for this key.",
             429: "AI quota or credit is finished. Check billing in the AI account."}
    if code in known:
        return AIError(known[code], stop=True)
    if code == 400:
        return AIError("The AI server refused this image. Try other photos or instructions.")
    err = AIError("The AI server was busy and did not answer. Please use Make again in a minute.")
    err.busy = code in BUSY
    return err


def _demo(images, size, grid):
    side = {"1K": 1024, "2K": 2048, "4K": 4096}[size]
    out = Image.new("RGB", (side, side), "white")
    n = 2 if grid else 1
    cell = side // n
    for i in range(n * n):
        pic = ImageOps.contain(images[0].convert("RGB"), (int(cell * .8), int(cell * .8)))
        pic = ImageOps.mirror(pic) if i % 2 else pic
        out.paste(pic, (i % n * cell + (cell - pic.width) // 2, i // n * cell + (cell - pic.height) // 2))
    d = ImageDraw.Draw(out)
    for i in range(n * n):
        d.text((i % n * cell + cell // 2, i // n * cell + cell - 20), "DEMO - no AI used", fill="red", anchor="mb",
               font_size=cell // 28)
    return out


def generate(prompt, images, size, grid=False):
    """Instant request at the standard price. Returns (image, USD)."""
    if demo_mode():
        return _demo(images, size, grid), 0.0
    contents, config = _request(prompt, images, size)
    for attempt in (1, 2):
        try:
            reply = _client().models.generate_content(model=MODEL, contents=contents, config=config)
            break
        except AIError:
            raise
        except Exception as exc:
            err = _explain(exc)
            if attempt == 2 or not getattr(err, "busy", False):
                raise err
            time.sleep(RETRY_WAIT)
    usd = cost(reply.usage_metadata, size, False)
    picture = _picture(reply)
    if picture is None:
        raise AIError("The AI server returned no image. Try different instructions.", cost=usd)
    return picture, usd


def submit(requests):
    """requests: list of dicts with key, prompt, images, size, grid. Returns the batch job name."""
    if demo_mode():
        name = f"demo/{uuid.uuid4()}"
        _demo_jobs[name] = [(r["key"], _demo(r["images"], r["size"], r["grid"])) for r in requests]
        return name
    src = []
    for r in requests:
        contents, config = _request(r["prompt"], r["images"], r["size"])
        src.append({"contents": contents, "config": config, "metadata": {"key": r["key"]}})
    try:
        return _client().batches.create(model=MODEL, src=src, config={"display_name": "product-studio"}).name
    except AIError:
        raise
    except Exception as exc:
        raise _explain(exc)


def check(name, sizes):
    """None while Google is still working, else (key, image or None, USD, error text) for each reply, one at a time:
    an open 4K image needs about 50 MB, and the free server has 512 MB for everything.
    sizes maps key -> image size, for the cost when a reply has no token counts."""
    if name.startswith("demo/"):
        return [(k, im, 0.0, "") for k, im in _demo_jobs.pop(name, [])]
    try:
        job = _client().batches.get(name=name)
    except Exception as exc:
        print(f"[gemini] could not read batch {name}: {exc}", flush=True)
        return None  # a network problem: look again later, nothing is lost
    state = str(getattr(job.state, "value", job.state))
    if state in ("JOB_STATE_PENDING", "JOB_STATE_QUEUED", "JOB_STATE_RUNNING", "JOB_STATE_UPDATING", "JOB_STATE_PAUSED"):
        return None
    keys = list(sizes)
    if state != "JOB_STATE_SUCCEEDED":
        why = {"JOB_STATE_EXPIRED": "The AI server did not finish within 24 hours.",
               "JOB_STATE_CANCELLED": "The batch was cancelled."}.get(state, "The AI server could not run this batch.")
        return [(k, None, 0.0, why) for k in keys]
    return _replies((job.dest.inlined_responses if job.dest else None) or [], keys, sizes)


def _replies(items, keys, sizes):
    for i in range(len(items)):
        item, items[i] = items[i], None  # let go of each reply once it is used
        key = (item.metadata or {}).get("key") or (keys[i] if i < len(keys) else "")
        if item.error or not item.response:
            yield key, None, 0.0, "The AI server could not make this image."
            continue
        usd = cost(item.response.usage_metadata, sizes.get(key, "2K"), True)
        picture = _picture(item.response)
        item = None
        yield key, picture, usd, "" if picture else "The AI server returned no image."
        picture = None
