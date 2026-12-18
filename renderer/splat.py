"""Dependency-free point-splat renderer used by every view engine.

Surfaces are sampled densely (several points per output pixel), projected through a pinhole camera, depth
tested per pixel, and the nearest point wins. Small gaps between points are closed afterwards. Rendering is
done at a supersampled size and reduced with area averaging, which gives anti-aliased edges.
"""

import numpy as np
import cv2


class Camera:
    """Camera orbiting an object whose vertical axis is image-down +y, front facing +z (towards the viewer).

    azimuth_deg: positive values move the camera to the product's right-hand side.
    elevation_deg: positive values lift the camera and look down onto the product.
    distance: in the same units as the points (pixels of the source photo).
    """

    def __init__(self, azimuth_deg, elevation_deg, distance):
        self.az = np.radians(azimuth_deg)
        self.el = np.radians(elevation_deg)
        self.distance = float(distance)
        ca, sa = np.cos(self.az), np.sin(self.az)
        ce, se = np.cos(self.el), np.sin(self.el)
        # Rotation about the vertical axis brings object azimuth `az` to the camera centre.
        self.yaw = np.array([[ca, 0.0, -sa], [0.0, 1.0, 0.0], [sa, 0.0, ca]])
        self.x_axis = np.array([1.0, 0.0, 0.0])
        self.y_axis = np.array([0.0, ce, se])       # image down
        self.z_axis = np.array([0.0, -se, ce])      # towards the camera (up is -y)

    def to_camera(self, pts):
        """pts (N,3) object frame -> (u, v, depth, rotated pts)."""
        p = pts @ self.yaw.T
        u = p @ self.x_axis
        v = p @ self.y_axis
        depth = self.distance - p @ self.z_axis
        return u, v, depth, p

    def facing(self, normals):
        n = normals @ self.yaw.T
        return n @ self.z_axis


class SplatTarget:
    """Accumulates splatted points into a depth-tested image."""

    def __init__(self, width, height, scale, origin_u, origin_v, supersample=1.5):
        self.ss = float(supersample)
        self.w = int(np.ceil(width * self.ss))
        self.h = int(np.ceil(height * self.ss))
        self.scale = scale * self.ss
        self.ou, self.ov = origin_u, origin_v
        self.depth = np.full(self.h * self.w, np.inf, dtype=np.float32)
        self.color = np.zeros((self.h * self.w, 3), dtype=np.float32)
        self.hits = np.zeros(self.h * self.w, dtype=bool)

    def add(self, u, v, depth, rgb, distance):
        # Perspective projection about the image origin.
        k = distance / np.maximum(depth, 1e-3)
        x = ((u - self.ou) * k * self.scale + self.w / 2).astype(np.int64)
        y = ((v - self.ov) * k * self.scale + self.h / 2).astype(np.int64)
        ok = (x >= 0) & (x < self.w) & (y >= 0) & (y < self.h)
        if not ok.any():
            return
        idx = y[ok] * self.w + x[ok]
        d = depth[ok].astype(np.float32)
        c = rgb[ok]
        # Nearest point per pixel inside this batch.
        order = np.lexsort((d, idx))
        idx, d, c = idx[order], d[order], c[order]
        first = np.ones(len(idx), dtype=bool)
        first[1:] = idx[1:] != idx[:-1]
        idx, d, c = idx[first], d[first], c[first]
        closer = d < self.depth[idx]
        idx, d, c = idx[closer], d[closer], c[closer]
        self.depth[idx] = d
        self.color[idx] = c
        self.hits[idx] = True

    def finish(self, out_w, out_h):
        """-> RGBA uint8 image (out_w x out_h) with anti-aliased alpha."""
        hits = self.hits.reshape(self.h, self.w).astype(np.uint8) * 255
        color = self.color.reshape(self.h, self.w, 3)
        # Close sub-pixel gaps between neighbouring points, then fill them from their neighbours.
        closed = cv2.morphologyEx(hits, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)))
        holes = (closed > 0) & (hits == 0)
        if holes.any():
            img8 = np.clip(color, 0, 255).astype(np.uint8)
            img8 = cv2.inpaint(img8, holes.astype(np.uint8) * 255, 2, cv2.INPAINT_TELEA)
            color = img8.astype(np.float32)
        alpha = (closed > 0).astype(np.float32)
        premult = color * alpha[..., None]
        size = (out_w, out_h)
        a = cv2.resize(alpha, size, interpolation=cv2.INTER_AREA)
        c = cv2.resize(premult, size, interpolation=cv2.INTER_AREA)
        rgb = np.where(a[..., None] > 1e-3, c / np.maximum(a[..., None], 1e-3), 255.0)
        out = np.dstack([np.clip(rgb, 0, 255), np.clip(a * 255.0, 0, 255)]).astype(np.uint8)
        return out
