"""Stable Fast 3D (Stability AI) image-to-3D adapter. NOT tested by the developer (gated download).

Licence: Stability AI Community License. Free commercial use for organisations or individuals with less than
USD 1 million annual revenue; commercial users must register with Stability AI; "Powered by Stability AI" must
be displayed. Above that revenue an Enterprise licence is required. Weights are gated on Hugging Face: the
licence owner must accept the terms with their own account, then `huggingface-cli login` on the renderer machine.

About 6 GB of VRAM per image. It also runs on a CPU (slowly), so it is the only learned engine that can run on a
PC without an NVIDIA GPU. Its texture is coarse; the real photo is projected back wherever it saw the product.
"""

import os
import sys
from pathlib import Path

_model = None


def available():
    repo = os.getenv("SF3D_REPO", "").strip()
    return bool(repo) and Path(repo).is_dir()


def _load():
    global _model
    if _model is not None:
        return
    repo = os.environ["SF3D_REPO"]
    if repo not in sys.path:
        sys.path.insert(0, repo)
    import torch
    from sf3d.system import SF3D

    device = "cuda" if torch.cuda.is_available() else "cpu"
    _model = SF3D.from_pretrained("stabilityai/stable-fast-3d", config_name="config.yaml",
                                  weight_name="model.safetensors")
    _model.to(device)
    _model.eval()
    _model._demaison_device = device


def reconstruct(rgba_image):
    import torch
    import trimesh

    _load()
    image = rgba_image.convert("RGBA").resize((512, 512))
    with torch.no_grad():
        mesh, _ = _model.run_image(image, bake_resolution=int(os.getenv("SF3D_TEXTURE", "1024")), remesh="none")
    if isinstance(mesh, list):
        mesh = mesh[0]
    if isinstance(mesh, trimesh.Scene):
        mesh = mesh.dump(concatenate=True)
    return mesh
