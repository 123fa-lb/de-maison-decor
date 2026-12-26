"""Gemini image requests. One request = one paid image. Nothing here retries automatically.

Batch requests cost half the standard price and usually finish in minutes (Google allows up to 24 hours)."""
import base64
import json
import os
import re
import tempfile
import time
import uuid
from functools import partial
from io import BytesIO
from types import SimpleNamespace
from urllib.request import Request, urlopen

from PIL import Image, ImageDraw, ImageOps

from . import store

# Own setting name, so an older GEMINI_IMAGE_MODEL left on the server cannot switch the model (and its price).
MODEL = os.getenv("STUDIO_IMAGE_MODEL", "gemini-nano-banana-3").strip()
BUSY = (500, 502, 503, 504)  # Google was busy: nothing is charged, so one more try is safe
# Google list prices in USD, checked December 2026: https://ai.google.dev/gemini-api/docs/pricing
IMAGE_PRICE = {"1K": 0.0336, "2K": 0.0504, "4K": 0.113}
INPUT_PER_M, TEXT_PER_M, IMAGE_PER_M = 1.50, 7.50, 30.00
BATCH = 0.5
RETRY_WAIT = float(os.getenv("RETRY_WAIT", "15"))
SPECIAL = re.compile(rb'["\\]')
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


def _open(data):
    im = Image.open(BytesIO(data))
    im.load()
    return im if im.mode == "RGB" else im.convert("RGB")  # convert() alone would hold a 4K image twice


def _picture(response):
    for cand in response.candidates or []:
        for part in (cand.content.parts if cand.content else None) or []:
            if part.inline_data and part.inline_data.data:
                return _open(part.inline_data.data)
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


def _slim(chunks, big):
    """Reads a JSON answer in pieces. Long texts (the images) go to the file `big`, and "@start:length" takes their place,
    so an answer of any size needs almost no memory. Returns the small JSON that is left."""
    out, text, begin, inside, escaped = bytearray(), bytearray(), None, False, False

    def add(part):
        nonlocal begin
        if begin is None and len(text) + len(part) > 65536:
            begin = big.tell()
            big.write(text)
            text.clear()
        if begin is None:
            text.extend(part)
        else:
            big.write(part)

    for chunk in chunks:
        pos = 0
        while pos < len(chunk):
            if not inside:
                end = chunk.find(b'"', pos)
                if end < 0:
                    out += chunk[pos:]
                    break
                out += chunk[pos:end + 1]
                pos, inside = end + 1, True
            elif escaped:
                add(chunk[pos:pos + 1])
                pos, escaped = pos + 1, False
            else:
                hit = SPECIAL.search(chunk, pos)
                end = hit.start() if hit else len(chunk)
                add(chunk[pos:end])
                pos = end + 1
                if not hit:
                    break
                if hit.group() == b"\\":
                    add(b"\\")
                    escaped = True
                else:
                    out += text if begin is None else b"@%d:%d" % (begin, big.tell() - begin)
                    out += b'"'
                    text.clear()
                    begin, inside = None, False
    return bytes(out)


def _long(value, big):
    """The bytes of a base64 text, also when _slim moved it to the file."""
    raw = value.encode()
    if raw.startswith(b"@"):
        start, length = map(int, raw[1:].split(b":"))
        big.seek(start)
        raw = big.read(length)
        if b"\\" in raw:
            raw = json.loads(b'"' + raw + b'"').encode()
    return base64.b64decode(raw + b"=" * (-len(raw) % 4), altchars=b"-_" if b"-" in raw or b"_" in raw else None)


def check(name, sizes):
    """None while Google is still working, else (key, image or None, USD, error text) for each reply, one at a time.
    A finished batch holds all its images in one answer of 100 MB and more, and the free server has 512 MB for everything,
    so the answer is read straight to a file and one image is opened at a time.
    sizes maps key -> image size, for the cost when a reply has no token counts."""
    if name.startswith("demo/"):
        return [(k, im, 0.0, "") for k, im in _demo_jobs.pop(name, [])]
    store.DATA.mkdir(parents=True, exist_ok=True)
    big = tempfile.TemporaryFile(dir=store.DATA)
    try:
        base = (os.getenv("GOOGLE_GEMINI_BASE_URL") or "https://generativelanguage.googleapis.com").rstrip("/")
        with urlopen(Request(f"{base}/v1beta/{name}", headers={"x-goog-api-key": api_key()}), timeout=120) as r:
            job = json.loads(_slim(iter(partial(r.read, 262144), b""), big))
    except Exception as exc:
        big.close()
        print(f"[gemini] could not read batch {name}: {type(exc).__name__} {exc}", flush=True)
        return None  # a network problem: look again later, nothing is lost
    about = job.get("metadata") or {}
    state = str(about.get("state") or "").rsplit("STATE_", 1)[-1]
    if state == "SUCCEEDED":
        found = about.get("output") or job.get("response") or {}
        return _replies((found.get("inlinedResponses") or {}).get("inlinedResponses") or [], list(sizes), sizes, big)
    big.close()
    why = {"EXPIRED": "The AI server did not finish within 24 hours.", "CANCELLED": "The batch was cancelled.",
           "FAILED": "The AI server could not run this batch."}.get(state)
    return [(k, None, 0.0, why) for k in sizes] if why else None


def _usage(u):
    """The token counts of a reply in the shape cost() reads."""
    return u and SimpleNamespace(
        prompt_token_count=u.get("promptTokenCount"), candidates_token_count=u.get("candidatesTokenCount"),
        thoughts_token_count=u.get("thoughtsTokenCount"),
        candidates_tokens_details=[SimpleNamespace(modality=d.get("modality"), token_count=d.get("tokenCount"))
                                   for d in u.get("candidatesTokensDetails") or []])


def _replies(items, keys, sizes, big):
    with big:
        for i, item in enumerate(items):
            key = (item.get("metadata") or {}).get("key") or (keys[i] if i < len(keys) else "")
            answer = item.get("response")
            if item.get("error") or not answer:
                yield key, None, 0.0, "The AI server could not make this image."
                continue
            if key not in sizes:  # already saved before a restart
                continue
            data = next((p["inlineData"]["data"] for cand in answer.get("candidates") or []
                         for p in (cand.get("content") or {}).get("parts") or []
                         if (p.get("inlineData") or {}).get("data") and not p.get("thought")), None)
            picture = _open(_long(data, big)) if data else None
            yield (key, picture, cost(_usage(answer.get("usageMetadata")), sizes[key], True),
                   "" if picture else "The AI server returned no image.")
            picture = None
