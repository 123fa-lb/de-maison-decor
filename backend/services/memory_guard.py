# DEMAISON_MEMORY_V5
"""
Memory protection for small servers (Render Free: 512 MB for the WHOLE instance).

ROOT CAUSE OF THE PRODUCTION OUT-OF-MEMORY (see MEMORY_ANALYSIS.md)
    Every image request that needed a product cut-out (dimension images, the free product count that runs before
    infographic / lifestyle images, the white-background tools) called rembg with the "isnet-general-use" ONNX model:
        multi_item_dimensions.default_segmenter -> white_background._get_session()
        -> rembg.new_session("isnet-general-use")   (179 MB download, then an ONNX Runtime session)
    Importing rembg also imports pymatting / numba / scipy. On a 512 MB instance that is already running FastAPI,
    google-genai and pymongo, the download + model load is enough to cross the limit (Render: "Ran out of memory
    (used over 512MB)"). Separately, the V4 dimension renderer itself peaked at ~360 MB (single) and ~810 MB
    (multi-item, measured) because it used full-size float / int64 work arrays; V5 removes that without changing
    a single output pixel.

WHAT THIS MODULE PROVIDES
    low_memory_mode()   ON automatically on Render (RENDER=true) or with DEMAISON_LOW_MEMORY=1. In this mode the
                        rembg / ONNX model is NEVER imported or downloaded; products are separated with the
                        lightweight light-background method, and photos that need the heavy model get a clear,
                        professional message (or, for single-product dimensions, the existing one-request
                        white-background preparation).
    heavy_section()     only ONE heavy local image job at a time (DEMAISON_HEAVY_JOBS, default 1), so two
                        requests can never double the peak.
    log(stage, tag)     "[MAISON MEMORY] <tag> <stage> rss=..MB peak=..MB" lines in the backend log.
    release()           garbage collection after a heavy stage.
"""

import gc
import os
import sys
import threading
from contextlib import contextmanager

_HEAVY = None
_HEAVY_LOCK = threading.Lock()


def low_memory_mode():
    explicit = os.getenv("DEMAISON_LOW_MEMORY", "").strip()
    if explicit in ("0", "1"):
        return explicit == "1"
    return os.getenv("RENDER", "").strip().lower() == "true"


def heavy_segmentation_allowed():
    """rembg / ONNX may be used (never in low-memory mode)."""
    return not low_memory_mode()


def _semaphore():
    global _HEAVY
    with _HEAVY_LOCK:
        if _HEAVY is None:
            try:
                n = max(1, int(os.getenv("DEMAISON_HEAVY_JOBS", "1")))
            except ValueError:
                n = 1
            _HEAVY = threading.BoundedSemaphore(n)
        return _HEAVY


@contextmanager
def heavy_section(tag=""):
    """Serialise heavy local image processing (segmentation, dimension rendering, local white images)."""
    sem = _semaphore()
    sem.acquire()
    try:
        log("heavy-start", tag)
        yield
    finally:
        release()
        log("heavy-end", tag)
        sem.release()


def release():
    """Collect garbage and (glibc / Linux) hand freed heap memory back to the operating system."""
    gc.collect()
    if sys.platform.startswith("linux"):
        try:
            import ctypes
            ctypes.CDLL("libc.so.6").malloc_trim(0)
        except Exception:
            pass


def independent_check_enabled():
    """The second (pixel-detector) cross-check of local dimension renders. It needs ~200 MB at 2000 px, so it is
    OFF in low-memory mode unless DEMAISON_DIMENSION_INDEPENDENT_CHECK=1. The exact pixel audit always runs."""
    explicit = os.getenv("DEMAISON_DIMENSION_INDEPENDENT_CHECK", "").strip()
    if explicit in ("0", "1"):
        return explicit == "1"
    return not low_memory_mode()


def usage_mb():
    """(rss_mb, peak_mb) of this process, or (None, None) when the platform does not expose it."""
    try:
        rss = peak = None
        with open("/proc/self/status", encoding="ascii") as fh:
            for line in fh:
                if line.startswith("VmRSS:"):
                    rss = int(line.split()[1]) / 1024.0
                elif line.startswith("VmHWM:"):
                    peak = int(line.split()[1]) / 1024.0
        return rss, peak
    except OSError:
        pass
    try:                                                  # Windows / macOS: psutil when installed
        import psutil
        info = psutil.Process().memory_info()
        peak = getattr(info, "peak_wset", None)
        return info.rss / 2 ** 20, (peak / 2 ** 20 if peak else None)
    except Exception:
        return None, None


def log(stage, tag=""):
    if os.getenv("DEMAISON_MEMORY_LOG", "1").strip() == "0":
        return
    rss, peak = usage_mb()
    if rss is None:
        return
    extra = f" peak={peak:.0f}MB" if peak else ""
    print(f"[MAISON MEMORY] {tag} {stage} rss={rss:.0f}MB{extra}", flush=True)


def draft(src, limit, always=False):
    """
    JPEG only: let the decoder produce a smaller image directly (DCT scaling) when the photo is much larger than
    `limit` - a 24 MP photo then never exists in memory at full size (~70 MB saved). The result is always at least
    `limit` pixels on its longest side, and the caller still resizes to `limit` exactly as before.
    Used everywhere for references; for dimension inputs only in low-memory mode (identical output otherwise).
    """
    try:
        if (always or low_memory_mode()) and getattr(src, "format", "") == "JPEG" and max(src.size) > 2 * limit:
            scale = limit / float(max(src.size))          # aspect-correct: draft keeps BOTH sides >= request
            src.draft("RGB", (max(1, int(src.size[0] * scale)), max(1, int(src.size[1] * scale))))
    except Exception:
        pass
    return src


def rembg_loaded():
    """True when the heavy model stack has been imported in this process (diagnostics / tests)."""
    return any(name == "rembg" or name.startswith("rembg.") or name == "onnxruntime" for name in sys.modules)
