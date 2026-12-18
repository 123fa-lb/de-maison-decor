"""Render camera views of a textured 3D mesh, with the real photo projected back onto it.

Used by the learned engines (Hunyuan3D-2.1, Stable Fast 3D), which turn the product photo into a mesh. Their
own texture is a model estimate; wherever the photo saw the surface, the real photo pixels replace it, so the
product's true colour, finish and markings survive. Rendering uses the dependency-free point splatter in
renderer.splat (no nvdiffrast or Gaussian rasteriser, whose licences forbid commercial use).
"""

import numpy as np
import cv2

from renderer.splat import Camera, SplatTarget


class MeshDeclined(Exception):
    pass


def _surface_points(mesh, count, rng):
    """-> points (N,3), normals (N,3), colours (N,3) float, sampled uniformly by area."""
    import trimesh

    points, faces = trimesh.sample.sample_surface(mesh, count, seed=int(rng.integers(1 << 30)))
    normals = mesh.face_normals[faces]
    colors = np.full((len(points), 3), 180.0, dtype=np.float32)
    visual = mesh.visual
    try:
        if getattr(visual, "kind", None) == "texture" and visual.uv is not None:
            tri = mesh.triangles[faces]
            bary = trimesh.triangles.points_to_barycentric(tri, points)
            uv = (visual.uv[mesh.faces[faces]] * bary[:, :, None]).sum(axis=1)
            material = visual.material
            image = getattr(material, "baseColorTexture", None) or getattr(material, "image", None)
            if image is not None:
                tex = np.asarray(image.convert("RGB"), dtype=np.float32)
                h, w = tex.shape[:2]
                x = np.clip(uv[:, 0] % 1.0 * (w - 1), 0, w - 1)
                y = np.clip((1.0 - uv[:, 1] % 1.0) * (h - 1), 0, h - 1)
                colors = tex[y.astype(int), x.astype(int)]
        else:
            vc = visual.to_color().vertex_colors if hasattr(visual, "to_color") else visual.vertex_colors
            vc = np.asarray(vc, dtype=np.float32)[:, :3]
            tri = mesh.faces[faces]
            colors = vc[tri].mean(axis=1)
    except Exception:
        pass
    return points.astype(np.float32), normals.astype(np.float32), colors


def normalise(mesh, height_px):
    """Centre the mesh, make +y point down (image convention) and scale its height to height_px."""
    mesh = mesh.copy()
    lo, hi = mesh.bounds
    mesh.apply_translation(-(lo + hi) / 2.0)
    mesh.apply_scale(height_px / max(float(hi[1] - lo[1]), 1e-6))
    flip = np.diag([1.0, -1.0, -1.0, 1.0])          # y up -> y down, keep a right-handed frame
    mesh.apply_transform(flip)
    return mesh


def _silhouette(points, cam, size, distance):
    u, v, depth, _ = cam.to_camera(points)
    k = distance / np.maximum(depth, 1e-3)
    u, v = u * k, v * k
    mask = np.zeros((size, size), np.uint8)
    lo = np.array([u.min(), v.min()])
    span = max(u.max() - lo[0], v.max() - lo[1], 1e-6)
    x = ((u - lo[0]) / span * (size - 1)).astype(int)
    y = ((v - lo[1]) / span * (size - 1)).astype(int)
    mask[y, x] = 1
    return cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))


def _crop_norm(mask, size=128):
    ys, xs = np.nonzero(mask)
    if not len(xs):
        return np.zeros((size, size), np.uint8)
    crop = mask[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    return cv2.resize(crop.astype(np.uint8), (size, size), interpolation=cv2.INTER_NEAREST)


def calibrate_front(mesh, ref_mask, elevation=5.0):
    """Find the turn of the mesh that matches the photo (engines do not agree on which way is front)."""
    rng = np.random.default_rng(0)
    pts, _, _ = _surface_points(mesh, 60000, rng)
    height = float(np.ptp(pts[:, 1]))
    ref = _crop_norm(ref_mask)
    best = (-1.0, 0.0)
    for yaw in range(0, 360, 10):
        cam = Camera(yaw, elevation, 8 * height)
        sil = _crop_norm(_silhouette(pts, cam, 256, 8 * height))
        iou = float((sil & ref).sum() / max((sil | ref).sum(), 1))
        if iou > best[0]:
            best = (iou, float(yaw))
    return best[1], best[0]


def project_photo(points, normals, colors, photo_rgba, front_yaw, elevation, distance, strength=1.0):
    """Replace model colours by real photo pixels wherever the photo saw the surface."""
    cam = Camera(front_yaw, elevation, distance)
    u, v, depth, _ = cam.to_camera(points)
    k = distance / np.maximum(depth, 1e-3)
    u, v = u * k, v * k
    alpha = photo_rgba[..., 3] >= 128
    ys, xs = np.nonzero(alpha)
    x0, x1, y0, y1 = xs.min(), xs.max(), ys.min(), ys.max()
    # Fit the projected mesh box onto the photo's product box.
    sx = (x1 - x0) / max(float(np.ptp(u)), 1e-6)
    sy = (y1 - y0) / max(float(np.ptp(v)), 1e-6)
    px = x0 + (u - u.min()) * sx
    py = y0 + (v - v.min()) * sy
    h, w = alpha.shape
    xi = np.clip(np.round(px).astype(int), 0, w - 1)
    yi = np.clip(np.round(py).astype(int), 0, h - 1)
    facing = cam.facing(normals)
    zbuf = np.full(h * w, np.inf, np.float32)
    np.minimum.at(zbuf, yi * w + xi, depth.astype(np.float32))
    tol = 0.01 * float(np.ptp(depth)) + 1.0
    visible = (depth <= zbuf[yi * w + xi] + tol) & (facing > 0.15) & alpha[yi, xi]
    weight = (np.clip((facing - 0.15) / 0.35, 0, 1) * strength)[:, None]
    photo = photo_rgba[yi, xi, :3].astype(np.float32)
    out = colors.copy()
    out[visible] = colors[visible] * (1 - weight[visible]) + photo[visible] * weight[visible]
    seen = np.zeros(len(points), bool)
    seen[visible] = weight[visible, 0] > 0.5
    return out, seen


def render_mesh_view(mesh, photo_rgba, azimuth, elevation, *, front_yaw=0.0, photo_elevation=5.0,
                     points_per_px=2.5, supersample=1.5, max_unseen=None):
    """-> (RGBA array cropped to the product, info)."""
    rng = np.random.default_rng(1)
    height = float(np.ptp(mesh.bounds[:, 1]))
    area = float(mesh.area)
    count = int(np.clip(area * points_per_px * supersample ** 2, 2e5, 2.5e7))
    pts, nrm, col = _surface_points(mesh, count, rng)
    distance = 8.0 * height
    col, seen = project_photo(pts, nrm, col, photo_rgba, front_yaw, photo_elevation, distance)
    cam = Camera(front_yaw + azimuth, elevation, distance)
    facing = cam.facing(nrm)
    keep = facing > -0.05
    u, v, depth, _ = cam.to_camera(pts[keep])
    span = 1.3 * max(height, float(np.ptp(pts[:, 0])), float(np.ptp(pts[:, 2])))
    target = SplatTarget(span, span, 1.0, float((u.max() + u.min()) / 2), float((v.max() + v.min()) / 2),
                         supersample)
    target.add(u, v, depth, col[keep], distance)
    rgba = target.finish(int(span), int(span))
    ys, xs = np.nonzero(rgba[..., 3] > 8)
    if not len(xs):
        raise MeshDeclined("empty render")
    if ys.min() == 0 or xs.min() == 0 or ys.max() == rgba.shape[0] - 1 or xs.max() == rgba.shape[1] - 1:
        raise MeshDeclined("the view does not fit the frame")
    crop = rgba[max(0, ys.min() - 4): ys.max() + 5, max(0, xs.min() - 4): xs.max() + 5]
    w = np.maximum(facing[keep], 0)
    unseen = float((w * ~seen[keep]).sum() / max(w.sum(), 1e-6))
    info = {"azimuth": azimuth, "elevation": elevation, "model_texture_fraction": round(unseen, 4)}
    if max_unseen is not None and unseen > max_unseen:
        raise MeshDeclined(f"{unseen:.0%} of this view would be estimated texture")
    return crop, info
