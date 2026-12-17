from contextlib import closing
from io import BytesIO
from urllib.parse import quote
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from PIL import Image, UnidentifiedImageError
from backend.services.white_background import process_white

app = FastAPI(title="Maison Studio API", version="1.1.0")
from backend.auth import router as auth_router, protect_api, allowed_origins
from backend.auth import database
app.include_router(auth_router)
app.middleware("http")(protect_api)

app.add_middleware(
    CORSMiddleware,
    allow_credentials=True,
    allow_origins=allowed_origins(),
    allow_methods=["*"], allow_headers=["*"],
    # DEMAISON_CORS_HEADERS_V1: X-DeMaison-Dimension-Verified was missing, so the browser hid the verification
    # result from the frontend and a FAILED multi-item image could still be approved.
    # DEMAISON_CLIENT_MESSAGES_V5: the app shows X-DeMaison-Review / X-DeMaison-Client-Message (professional text);
    # technical diagnostics (X-DeMaison-QA-Warnings ...) are no longer exposed to the browser - see the backend log.
    expose_headers=["X-DeMaison-QA", "X-DeMaison-Dimension-Mode", "X-DeMaison-Pieces",
                    "X-DeMaison-Dimension-Verified", "X-Closeup-QA", "X-Closeup-Mode", "X-DeMaison-Infographic-Theme", "X-DeMaison-Infographic-Design",
                    "X-DeMaison-Infographic-Check", "X-DeMaison-Product-Count", "X-DeMaison-Dimension-Checks",
                    "X-DeMaison-Review", "X-DeMaison-Client-Message", "X-DeMaison-White-Mode", "X-DeMaison-History"],
)

@app.get("/")
def home():
    return {"app": "Maison Studio", "status": "running"}

@app.get("/api/health")
def health():
    return {"success": True, "message": "Maison Studio backend connected"}


# DEMAISON_MEMORY_V5: login-protected memory status, to verify the Render instance after deployment.
@app.get("/api/maison/memory")
def memory_status():
    from backend.services import memory_guard
    rss, peak = memory_guard.usage_mb()
    return {"rss_mb": round(rss, 1) if rss else None, "peak_mb": round(peak, 1) if peak else None,
            "low_memory_mode": memory_guard.low_memory_mode(),
            "heavy_segmentation_model_loaded": memory_guard.rembg_loaded()}

@app.post("/api/generate/white")
def generate_white(file: UploadFile = File(...)):
    if file.content_type and not file.content_type.startswith("image/"):
        raise HTTPException(400, "Please upload an image file")
    try:
        content = file.file.read(20 * 1024 * 1024 + 1)
        if len(content) > 20 * 1024 * 1024:
            raise HTTPException(413, "Image exceeds 20 MB limit")
        with Image.open(BytesIO(content)) as source:
            if source.width * source.height > 50_000_000:
                raise HTTPException(413, "Image dimensions too large")
            from backend.services import memory_guard
            with memory_guard.heavy_section("white-endpoint"):
                result = process_white(source)
        output = BytesIO()
        result.save(output, format="JPEG", quality=95, subsampling=0)
        output.seek(0)
        return StreamingResponse(output, media_type="image/jpeg", headers={"Cache-Control": "no-store"})
    except HTTPException:
        raise
    except (UnidentifiedImageError, OSError):
        raise HTTPException(400, "Invalid or unreadable image")
    except ValueError:
        raise HTTPException(422, "This photo could not be prepared. Please try a clear product photo on a plain light background.")
    except Exception as exc:
        print(f"[Maison] White background error: {exc}", flush=True)
        raise HTTPException(500, cm.GENERATION_FAILED)


# Maison Studio: local CPU white-background generation
from io import BytesIO
from fastapi import UploadFile, File, HTTPException
from fastapi.responses import Response
from PIL import Image, ImageOps
from starlette.concurrency import run_in_threadpool

def _generate_white_image(data: bytes) -> bytes:
    from backend.services.white_background import process_white

    from backend.services import memory_guard
    with Image.open(BytesIO(data)) as source:
        source = ImageOps.exif_transpose(source)
        with memory_guard.heavy_section("white-test"):
            result = process_white(source)

    output = BytesIO()
    result.convert("RGB").save(
        output,
        format="JPEG",
        quality=95,
        subsampling=0
    )
    return output.getvalue()

@app.post("/api/white-test")
async def white_test(file: UploadFile = File(...)):
    try:
        data = await file.read()

        if not data:
            raise ValueError("Empty image uploaded")

        if len(data) > 25 * 1024 * 1024:
            raise ValueError("Image exceeds 25 MB limit")

        result = await run_in_threadpool(
            _generate_white_image, data
        )

        return Response(
            content=result,
            media_type="image/jpeg",
            headers={"Cache-Control": "no-store"}
        )

    except Exception as exc:
        raise HTTPException(
            status_code=422,
            detail="This photo could not be prepared. Please try a clear product photo on a plain light background."
        )
import logging
import threading
from io import BytesIO
from pathlib import Path
from datetime import datetime, time, timedelta, timezone

from dotenv import load_dotenv
from fastapi import File, Form, UploadFile, HTTPException
from fastapi.responses import Response
from PIL import Image, ImageOps, ImageDraw, ImageFont

load_dotenv(Path(__file__).resolve().parents[1] / ".env")

from backend import usage as image_usage
from backend.services import client_messages as cm
from backend.services import gemini_client
from backend.services import white_views
from backend.usage import record as maison_record

MAISON_CATEGORIES = {
    "white": "White Background",
    "closeup": "Close-up",
    "lifestyle": "Lifestyle",
    "infographic": "Infographic",
    "dimension": "Dimension",
}

@app.get("/api/maison/usage")
def maison_usage():
    return {
        **image_usage.totals(),
        "configured": bool(gemini_client.configured_key()),
        "model": gemini_client.image_model(),
        "balance_inr": None,
        "balance_note": "View your current balance in Google AI Studio Billing.",
    }


def maison_prompt(category, sku, note, width, height, depth, unit, variation):
    preserve = """
You are an expert luxury e-commerce product photographer.
Edit the PROVIDED PRODUCT PHOTO. The photo is the source of truth.
Keep the product's exact shape, proportions, material, stitching,
surface texture, pattern, branding, and original colors.
Do not replace the product with a similar-looking item.
Do not invent product features or accessories.
Create one polished commercial product image.
Square composition, professional lighting, natural shadows,
clean edges, no watermark, no unrelated text.
"""

    instructions = {
        "white": """
Create a professional marketplace packshot.
Pure white (#FFFFFF) background.
Entire product visible and centered.
Soft realistic contact shadow.
Do not remove genuine product components.
""",
        "closeup": """
Create a premium close-up detail photograph of the actual product.
Show a meaningful material, stitching, finish, texture or craftsmanship
detail visible in the reference. Do not invent microscopic detail.
Professional studio macro photography.
""",
        "lifestyle": """
Place this exact product naturally into a premium,
realistic interior appropriate for its use.
Tasteful modern decor, beautiful natural lighting,
photorealistic commercial photography.
Keep the product clearly visible and recognizable.
""",
        "infographic": """
Create a refined luxury e-commerce product infographic.
Use an elegant minimal layout, restrained typography,
clear visual hierarchy, and the actual product photo.
Only use verified product details from the user instructions.
Do not invent features, materials, benefits or measurements.
""",
        "dimension": """
Create a premium e-commerce dimension image.
Keep the complete product visible against a clean neutral background.
Leave clear negative space for dimension labels.
Do not invent numerical measurements.
"""
    }

    prompt = (
        preserve
        + "\nTASK:\n" + instructions[category]
        + f"\nSKU: {sku}\nVariation: {variation}\n"
        + f"\nAdditional customer instructions: {note or 'None'}\n"
    )

    if category == "dimension":
        prompt += (
            f"\nActual dimensions provided by customer: "
            f"width={width or 'not provided'}, "
            f"height={height or 'not provided'}, "
            f"depth={depth or 'not provided'}, unit={unit}.\n"
            "Do not render numerical measurement text. "
            "The application will overlay verified measurements."
        )

    return prompt

def maison_dimension_overlay(image, width, height, depth, unit):
    """Add verified measurements, never AI-guessed numbers."""
    entries = [
        ("W", width),
        ("H", height),
        ("D", depth),
    ]
    entries = [(label, value) for label, value in entries if str(value).strip()]
    if not entries:
        return image

    image = image.convert("RGB")
    draw = ImageDraw.Draw(image)
    w, h = image.size

    try:
        font_path = r"C:\Windows\Fonts\arialbd.ttf"
        font = ImageFont.truetype(font_path, max(25, w // 34))
    except Exception:
        font = ImageFont.load_default()

    labels = "    ".join(f"{label}: {value} {unit}" for label, value in entries)

    box_h = max(95, h // 11)
    draw.rounded_rectangle(
        (w * .06, h - box_h - 25, w * .94, h - 25),
        radius=18,
        fill=(245, 243, 239),
        outline=(210, 204, 195),
        width=2
    )
    draw.text(
        (w // 2, h - box_h // 2 - 25),
        labels,
        font=font,
        fill=(35, 34, 32),
        anchor="mm"
    )
    return image

@app.post("/api/maison/generate")
async def maison_generate(
    file: UploadFile = File(...),
    category: str = Form(...),
    sku: str = Form("Product"),
    note: str = Form(""),
    width: str = Form(""),
    height: str = Form(""),
    depth: str = Form(""),
    unit: str = Form("cm"),
    variation: int = Form(1)
):
    if category not in MAISON_CATEGORIES:
        raise HTTPException(400, "Unsupported image category")
    if category == "white":
        if variation not in white_views.ANGLES:
            raise HTTPException(422, "White variation must be between 1 and 4")
        if variation == 1:
            from backend.services.studio_generator import _white_local_response
            return await _white_local_response(file, sku, variation, False)
    if category == "dimension":
        from backend.services.studio_generator import _local_dimension_response, single_dim
        try:
            spec = single_dim.single_dimension_spec(width, height, depth, unit)
        except single_dim.DimensionInputError as exc:
            raise HTTPException(422, str(exc)) from None
        return await _local_dimension_response([file], None, spec, width, height, depth, unit, "", sku, variation, False)

    return await run_in_threadpool(_legacy_gemini_generate, file, category, sku, note, width, height, depth, unit, variation)


def _legacy_gemini_generate(file, category, sku, note, width, height, depth, unit, variation):
    from google.genai import types
    from backend.services import catalog_quality
    from backend.services.infographic_prompt import build_infographic_prompt
    from backend.services.studio_generator import _UsageMeter, _meter_tokens

    key = gemini_client.configured_key()
    model = gemini_client.image_model()

    if not key:
        raise HTTPException(503, cm.GENERATION_FAILED)

    data = file.file.read(20 * 1024 * 1024 + 1)

    if not data or len(data) > 20 * 1024 * 1024:
        raise HTTPException(413, "Image missing or exceeds 20 MB")

    meter = None
    try:
        with Image.open(BytesIO(data)) as source:
            if source.width * source.height > 50_000_000:
                raise HTTPException(413, "Image dimensions too large")
            reference = ImageOps.exif_transpose(source).convert("RGB")
            reference.thumbnail((2048, 2048))

        source_buffer = BytesIO()
        reference.save(source_buffer, "JPEG", quality=94)

        if category == "white":
            prompt = white_views.build_white_prompt(variation, note=note)
        elif category == "closeup":
            from backend.services.closeup_multi import build_auto_closeup_prompt
            prompt = build_auto_closeup_prompt(note)
        elif category == "infographic":
            prompt = build_infographic_prompt(note)
        else:
            from backend.services.photo_finish import FINISHING
            prompt = maison_prompt(category, sku, note, width, height, depth, unit, variation) + "\n\n" + FINISHING

        original = types.Part.from_bytes(data=source_buffer.getvalue(), mime_type="image/jpeg")
        parts = [original, types.Part.from_text(text=prompt)]
        config = types.GenerateContentConfig(response_modalities=["IMAGE", "TEXT"],
                                             image_config=types.ImageConfig(aspect_ratio="1:1"))
        meter = _UsageMeter(gemini_client.connect(key))
        with closing(meter) as client:
            response = gemini_client.generate_image(
                client.models,
                model=model,
                contents=[types.Content(role="user", parts=parts)],
                config=config,
            )

            image_bytes = gemini_client.first_image_bytes(response)
            if not image_bytes:
                raise gemini_client.NoImageError("Gemini returned no final image")
            catalog_status = None
            if category in ("white", "closeup", "infographic"):
                image_bytes, catalog_status = catalog_quality.check_generated(
                    f"{sku}/{category} #{variation}", client, types, model, config, parts, image_bytes, response,
                    category=category, originals=[original], variation=variation, note=note,
                )
                if image_bytes is None:
                    raise HTTPException(422, cm.GENERATION_FAILED)

        with Image.open(BytesIO(image_bytes)) as generated:
            generated = ImageOps.exif_transpose(generated).convert("RGB")

            # 2000x2000 delivery canvas; not a claim of native 2K detail.
            canvas = Image.new("RGB", (2000, 2000), "white")
            fitted = ImageOps.contain(
                generated, (2000, 2000), Image.Resampling.LANCZOS
            )
            canvas.paste(
                fitted,
                ((2000 - fitted.width) // 2,
                 (2000 - fitted.height) // 2)
            )

            if category == "dimension":
                canvas = maison_dimension_overlay(
                    canvas, width, height, depth, unit
                )

            output = BytesIO()
            canvas.save(
                output,
                "JPEG",
                quality=95,
                subsampling=0
            )

        maison_record(
            sku, category, model, True,
            *_meter_tokens(meter), variation=variation, provider_calls=meter.calls,
        )

        headers = {
            "Cache-Control": "no-store",
            "X-DeMaison-SKU": quote(sku[:180], safe=""),
            "X-DeMaison-Category": category,
        }
        if category == "white":
            headers["X-DeMaison-White-Mode"] = "generated-view"
        if catalog_status:
            headers.update(cm.headers(*cm.status("ready" if catalog_status == "passed" else "review")))
        return Response(content=output.getvalue(), media_type="image/jpeg", headers=headers)

    except HTTPException:
        if meter is not None:
            maison_record(sku, category, model, False, *_meter_tokens(meter),
                          variation=variation, provider_calls=meter.calls)
        raise
    except Exception as exc:
        maison_record(sku, category, model, False, *_meter_tokens(meter), variation=variation,
                      provider_calls=meter.calls if meter else None)
        print(f"[MAISON GEMINI] {category}: {gemini_client.error_summary(exc)}", flush=True)
        raise HTTPException(502, cm.GENERATION_FAILED) from None


from backend.services.studio_generator import router as studio_router
app.include_router(studio_router)



# DE MAISON DECOR: date-wise per-image usage report (no provider credentials exposed).
from fastapi import Query


@app.get("/api/maison/report")
def maison_report_v2(date: str = Query(default=""), days: int = Query(default=7, ge=1, le=365)):
    tz = timezone(timedelta(hours=5, minutes=30))
    try:
        end = datetime.strptime(date, "%Y-%m-%d").date() if date else datetime.now(tz).date()
        start = end - timedelta(days=days - 1)
        start_utc = datetime.combine(start, time.min, tz).astimezone(timezone.utc).isoformat()
        end_utc = datetime.combine(end + timedelta(days=1), time.min, tz).astimezone(timezone.utc).isoformat()
    except (ValueError, OverflowError):
        raise HTTPException(400, "Use a valid YYYY-MM-DD date") from None

    records = []
    for row in image_usage.rows_between(start_utc, end_utc):
        try:
            local = datetime.fromisoformat(row["created_at"].replace("Z", "+00:00")).astimezone(tz)
        except (ValueError, TypeError):
            continue
        estimate = image_usage.estimate_usd(row)
        provider_calls = row.get("provider_calls")
        records.append({
            "id": str(row["_id"]), "created_at": row["created_at"], "date": local.date().isoformat(),
            "time": local.strftime("%I:%M %p"), "sku": row["sku"], "category": row["category"],
            "model": row["model"], "success": bool(row["success"]), "input_tokens": row.get("input_tokens"),
            "output_tokens": row.get("output_tokens"), "variation": row.get("variation") or 1,
            "regeneration": bool(row.get("regeneration")),
            "provider_requests": len(provider_calls) if provider_calls is not None else None,
            "cost_inr": None, "estimated_cost_usd": estimate,
            "cost_status": "Local processing" if row["model"].startswith("local-") else (
                "Estimated from usage and standard pricing" if estimate is not None else "Estimate unavailable"
            ),
        })
    total = len(records)
    retries = sum(row["regeneration"] for row in records)
    return {
        "start_date": start.isoformat(), "end_date": end.isoformat(),
        "requests": total, "successful": sum(row["success"] for row in records),
        "regenerations": retries, "regeneration_rate": round(retries / total * 100, 1) if total else 0,
        "input_tokens": sum(row["input_tokens"] or 0 for row in records),
        "output_tokens": sum(row["output_tokens"] or 0 for row in records),
        "verified_balance_inr": None, "records": records,
    }


# De Maison Decor generated-image archive (30-day retention)
from backend.image_history import router as image_history_router, archive_generated_image, start_history_cleanup
app.include_router(image_history_router)
app.middleware("http")(archive_generated_image)
start_history_cleanup()


def initialize_indexes():
    try:
        db = database()
        db.sessions.create_index("expires_at", expireAfterSeconds=0)
        db.image_usage.create_index("created_at")
    except Exception as exc:
        logging.getLogger(__name__).warning("Database indexes could not be initialized (%s)", type(exc).__name__)


@app.on_event("startup")
def start_index_setup():
    threading.Thread(target=initialize_indexes, daemon=True, name="maison-index-setup").start()
