"""Extract a product mask locally with the bundled U²-NetP model."""

from functools import lru_cache
from pathlib import Path
from threading import Lock

import numpy as np
from PIL import Image


_MODEL = Path(__file__).resolve().parents[1] / "assets" / "u2netp" / "u2netp.onnx"
_MEAN = np.array((0.485, 0.456, 0.406), dtype=np.float32)
_STD = np.array((0.229, 0.224, 0.225), dtype=np.float32)
_INFERENCE_LOCK = Lock()


@lru_cache(maxsize=1)
def _session():
    import onnxruntime as ort

    ort.disable_telemetry_events()
    options = ort.SessionOptions()
    options.intra_op_num_threads = 1
    options.inter_op_num_threads = 1
    options.enable_cpu_mem_arena = False
    options.enable_mem_pattern = False
    options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_BASIC
    return ort.InferenceSession(str(_MODEL), sess_options=options, providers=["CPUExecutionProvider"])


def cutout(image):
    resized = image.convert("RGB").resize((320, 320), Image.Resampling.LANCZOS)
    sample = np.asarray(resized, dtype=np.float32)
    sample /= max(float(sample.max()), 1.0)
    sample = (sample - _MEAN) / _STD
    tensor = np.ascontiguousarray(sample.transpose(2, 0, 1)[None])

    # Reuse one session and avoid overlapping inference allocations on small servers.
    with _INFERENCE_LOCK:
        session = _session()
        mask = session.run([session.get_outputs()[0].name], {session.get_inputs()[0].name: tensor})[0][0, 0]

    coverage = float((mask >= 0.5).mean())
    if not np.isfinite(mask).all() or mask.max() < 0.65 or not 0.002 <= coverage <= 0.95:
        raise ValueError("No reliable product foreground")

    opacity = np.clip((mask - 0.08) / 0.84, 0.0, 1.0)
    alpha = Image.fromarray((255 * opacity).astype(np.uint8)).resize(image.size, Image.Resampling.LANCZOS)
    result = image.convert("RGBA")
    result.putalpha(alpha)
    return result
