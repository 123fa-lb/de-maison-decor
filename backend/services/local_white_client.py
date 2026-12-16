"""Send White-angle jobs to a self-hosted reconstruction worker."""
import os
from urllib.parse import urlsplit

import httpx


class RendererUnavailable(RuntimeError):
    pass


class InvalidReference(ValueError):
    pass


async def render(data, variation, reference_angle):
    endpoint = os.getenv("DEMAISON_WHITE_WORKER_URL", "http://127.0.0.1:8781").strip().rstrip("/")
    token = os.getenv("DEMAISON_WHITE_WORKER_TOKEN", "").strip()
    address = urlsplit(endpoint)
    loopback = address.hostname in {"127.0.0.1", "localhost", "::1"}
    if not address.hostname or (not loopback and (address.scheme != "https" or not token)):
        raise RendererUnavailable("Configure an HTTPS worker with a token, or use a loopback worker.")
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(210, connect=5), trust_env=False, follow_redirects=False,
        ) as client:
            async with client.stream(
                "POST", endpoint + "/render", headers=headers, data={
                    "variation": str(variation), "reference_angle": str(reference_angle),
                }, files={"file": ("reference", data, "application/octet-stream")},
            ) as response:
                if response.status_code == 422:
                    raise InvalidReference("The worker could not prepare the photo.")
                response.raise_for_status()
                if response.headers.get("content-type", "").split(";")[0] != "image/jpeg":
                    raise RendererUnavailable("The worker did not return a JPEG.")
                image = bytearray()
                async for chunk in response.aiter_bytes():
                    image.extend(chunk)
                    if len(image) > 8 * 1024 * 1024:
                        raise RendererUnavailable("The worker response exceeded the image size limit.")
                if not image.startswith(b"\xff\xd8\xff") or not image.endswith(b"\xff\xd9"):
                    raise RendererUnavailable("The worker returned an incomplete image.")
                return bytes(image)
    except httpx.HTTPError as exc:
        raise RendererUnavailable("The local White worker could not complete the request.") from exc
