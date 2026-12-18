"""Renderer checks that run on any PC (CPU only, no model weights)."""
import base64
import json
import os
import unittest
from io import BytesIO
from unittest.mock import patch

import numpy as np
from PIL import Image, ImageDraw

from renderer import lathe


def patterned_vase(width=900, height=1200):
    """A turned vase photographed slightly from above, with vertical stripes so rotation is visible."""
    yy, xx = np.mgrid[0:height, 0:width].astype(np.float32)
    cx, top, bottom = width / 2, 150.0, 1050.0
    t = np.clip((yy - top) / (bottom - top), 0, 1)
    radius = 170 + 90 * np.sin(np.pi * t)                       # bulging body
    inside = (np.abs(xx - cx) <= radius) & (yy >= top) & (yy <= bottom)
    # Bottom rim seen from slightly above: an elliptical foot.
    foot = ((xx - cx) / 170.0) ** 2 + ((yy - bottom) / 30.0) ** 2 <= 1.0
    inside |= foot
    phi = np.degrees(np.arcsin(np.clip((xx - cx) / np.maximum(radius, 1), -1, 1)))
    stripes = (np.floor((phi + 90) / 15.0) % 2).astype(np.float32)
    shade = 0.75 + 0.25 * np.cos(np.radians(phi))
    rgb = np.stack([60 + 120 * stripes, 80 + 60 * stripes, 140 - 40 * stripes], axis=-1) * shade[..., None]
    rgba = np.zeros((height, width, 4), np.uint8)
    rgba[..., :3] = np.clip(rgb, 0, 255).astype(np.uint8)
    rgba[..., 3] = inside * 255
    rgba[~inside, :3] = 255
    return rgba


def jug():
    image = Image.new("RGBA", (800, 900), (255, 255, 255, 0))
    draw = ImageDraw.Draw(image)
    draw.rectangle((250, 150, 500, 800), fill=(90, 90, 90, 255))
    draw.ellipse((470, 300, 650, 600), outline=(90, 90, 90, 255), width=35)     # handle on one side
    return np.asarray(image)


class LatheTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.photo = patterned_vase()
        cls.model = lathe.build(cls.photo)

    def test_reconstruction_matches_the_photo(self):
        self.assertGreaterEqual(lathe.self_check(self.model, self.photo), 0.90)

    def test_three_quarter_view_is_a_new_view_not_a_copy(self):
        img, info = lathe.render_view(self.model, "three_quarter")
        self.assertEqual(img.shape[2], 4)
        self.assertLessEqual(info["unknown_fraction"], 0.08)
        front, _ = lathe.render(self.model, 0.0)
        # Same silhouette (it is a turned vase), so compare the surface only: the stripes must have turned.
        fa = np.asarray(Image.fromarray(front).resize((128, 160)), np.float32)
        fb = np.asarray(Image.fromarray(img).resize((128, 160)), np.float32)
        inside = (fa[..., 3] > 250) & (fb[..., 3] > 250)
        a = fa[..., :3].mean(axis=2)[inside]
        b = fb[..., :3].mean(axis=2)[inside]
        a, b = a - a.mean(), b - b.mean()
        ncc = float((a * b).sum() / np.sqrt((a * a).sum() * (b * b).sum()))
        self.assertLess(ncc, 0.95)

    def test_shape_with_a_handle_is_declined(self):
        with self.assertRaises(lathe.Declined):
            lathe.build(jug())


class ServerTests(unittest.TestCase):
    def setUp(self):
        from fastapi.testclient import TestClient
        self.enterContext(patch.dict(os.environ, {"RENDERER_TOKEN": "t" * 24, "RENDERER_ENGINES": "lathe"}))
        from renderer import server
        self.client = TestClient(server.app)
        self.addCleanup(self.client.close)
        out = BytesIO()
        Image.fromarray(patterned_vase()).save(out, "PNG")
        self.png = out.getvalue()

    def post(self, token):
        return self.client.post("/v1/views", headers={"Authorization": f"Bearer {token}"},
                                files={"image": ("p.png", self.png, "image/png")},
                                data={"views_json": json.dumps(["three_quarter"])})

    def test_wrong_token_is_refused(self):
        self.assertEqual(self.post("wrong-token-wrong-token").status_code, 401)

    def test_token_is_checked_before_multipart_parsing(self):
        self.assertEqual(self.client.post("/v1/views").status_code, 401)

    def test_invalid_image_returns_a_client_error(self):
        response = self.client.post("/v1/views", headers={"Authorization": f"Bearer {'t' * 24}"},
                                    files={"image": ("bad.png", b"unreadable", "image/png")})
        self.assertEqual(response.status_code, 422)

    def test_views_are_returned_with_the_right_token(self):
        result = self.post("t" * 24)
        self.assertEqual(result.status_code, 200, result.text)
        body = result.json()
        self.assertIn("three_quarter", body["views"])
        png = base64.b64decode(body["views"]["three_quarter"]["png_base64"])
        self.assertEqual(Image.open(BytesIO(png)).mode, "RGBA")


if __name__ == "__main__":
    unittest.main()
