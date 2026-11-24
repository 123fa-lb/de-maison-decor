import os
from io import BytesIO

import fal_client
import httpx
from PIL import Image

MODEL_ID = "fal-ai/flux-2/klein/9b/edit"


def generate_flux_image(prompt, reference_images):
    """
    prompt: existing De Maison Decor prompt
    reference_images: list of JPEG image bytes
    returns: generated image bytes
    """
    if os.getenv("IMAGE_PROVIDER") != "flux":
        raise RuntimeError("FLUX provider is not enabled")

    if os.getenv("DEMAISON_DISABLE_GEMINI") != "1":
        raise RuntimeError("Enable Gemini test lock first")

    if not os.getenv("FAL_KEY"):
        raise RuntimeError("FAL_KEY is missing")

    if not reference_images:
        raise ValueError("At least one reference image is required")

    size = int(os.getenv("FLUX_IMAGE_SIZE", "1024"))

    if size not in (768, 1024, 1536, 2048):
        raise ValueError("Unsupported FLUX test resolution")

    image_urls = []

    for data in reference_images:
        with Image.open(BytesIO(data)) as image:
            image = image.convert("RGB")
            image.thumbnail((1600, 1600))

            buffer = BytesIO()
            image.save(buffer, format="JPEG", quality=92)

        url = fal_client.upload(
            buffer.getvalue(),
            content_type="image/jpeg",
        )
        image_urls.append(url)

    result = fal_client.subscribe(
        MODEL_ID,
        arguments={
            "prompt": prompt,
            "image_urls": image_urls,
            "image_size": {
                "width": size,
                "height": size,
            },
            "num_images": 1,
            "output_format": "jpeg",
        },
    )

    images = result.get("images") or []

    if not images or not images[0].get("url"):
        raise RuntimeError("FLUX returned no image")

    image_url = images[0]["url"]

    with httpx.Client(timeout=120) as client:
        response = client.get(image_url)
        response.raise_for_status()
        data = response.content

    with Image.open(BytesIO(data)) as image:
        image.verify()

    return data
