"""Hunyuan3D-2.1 (Tencent) image-to-3D adapter. GPU server only; NOT tested by the developer (no GPU).

Licence: Tencent Hunyuan 3D 2.1 Community License. Commercial use is allowed, except that the licence does not
apply in the European Union, the United Kingdom or South Korea, and services above 1 million monthly active users
need a separate licence from Tencent. Read LICENSE in the Hunyuan3D-2.1 repository before deploying.

Setup (see renderer/README.md): clone https://github.com/Tencent-Hunyuan/Hunyuan3D-2.1, follow its install
steps (CUDA PyTorch, custom_rasterizer, DifferentiableRenderer), and point HUNYUAN3D_REPO at the clone.
About 10 GB of VRAM for the shape and 21 GB for the texture stage (29 GB together), per the project README.
"""

import os
import sys
import tempfile
from pathlib import Path

_shape = None
_paint = None


def available():
    repo = os.getenv("HUNYUAN3D_REPO", "").strip()
    if not repo or not Path(repo).is_dir():
        return False
    try:
        import torch
        return bool(torch.cuda.is_available())
    except Exception:
        return False


def _load():
    global _shape, _paint
    if _shape is not None:
        return
    repo = Path(os.environ["HUNYUAN3D_REPO"])
    for sub in ("", "hy3dshape", "hy3dpaint"):
        p = str(repo / sub) if sub else str(repo)
        if p not in sys.path:
            sys.path.insert(0, p)
    from hy3dshape.pipelines import Hunyuan3DDiTFlowMatchingPipeline
    from textureGenPipeline import Hunyuan3DPaintPipeline, Hunyuan3DPaintConfig

    model = os.getenv("HUNYUAN3D_MODEL", "tencent/Hunyuan3D-2.1")
    _shape = Hunyuan3DDiTFlowMatchingPipeline.from_pretrained(model)
    config = Hunyuan3DPaintConfig(max_num_view=int(os.getenv("HUNYUAN3D_VIEWS", "6")),
                                  resolution=int(os.getenv("HUNYUAN3D_TEXTURE", "512")))
    _paint = Hunyuan3DPaintPipeline(config)


def reconstruct(rgba_image):
    """PIL RGBA product cut-out -> textured trimesh.Trimesh."""
    import trimesh

    _load()
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "product.png"
        rgba_image.save(src)
        mesh = _shape(image=str(src))[0]
        shape_path = Path(tmp) / "shape.glb"
        mesh.export(shape_path)
        textured = _paint(str(shape_path), image_path=str(src))
        out = textured if isinstance(textured, (str, Path)) else getattr(textured, "path", None)
        if out is None:
            return textured if isinstance(textured, trimesh.Trimesh) else _as_mesh(textured)
        return _as_mesh(trimesh.load(str(out), force="mesh"))


def _as_mesh(obj):
    import trimesh
    if isinstance(obj, trimesh.Scene):
        return obj.dump(concatenate=True)
    return obj
