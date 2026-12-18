"""White Background (hybrid, zero Gemini) - pipeline rules and client messages.

The self-hosted renderer is replaced by small fakes here; renderer/tests covers the renderer itself.
"""
import os
import unittest
from io import BytesIO
from unittest.mock import patch

import numpy as np
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from backend import auth, image_history
from backend.main import app
from backend.services import client_messages, gemini_client, studio_generator
from backend.services import view_renderer_client as vr
from backend.services import white_pipeline as wp


def jpeg(image):
    out = BytesIO()
    image.convert("RGB").save(out, "JPEG", quality=95)
    return out.getvalue()


def vase(size=(400, 400), box=(130, 60, 270, 340), colour=(70, 90, 140), angle=0.0, cut_top=False):
    """A simple symmetric product on white (optionally tilted, or cut off at the top of the frame)."""
    image = Image.new("RGB", size, "white")
    draw = ImageDraw.Draw(image)
    x0, y0, x1, y1 = box
    draw.ellipse((x0, y0 + 60, x1, y1), fill=colour)
    draw.rectangle((x0 + 45, y0, x1 - 45, y0 + 120), fill=colour)
    if angle:
        image = image.rotate(angle, resample=Image.Resampling.BICUBIC, fillcolor="white")
    if cut_top:
        image = image.crop((0, y0 + 40, size[0], size[1]))
    return image


def other_view(colour=(150, 80, 50)):
    """A clearly different real photo of a product (a wide box seen from the side)."""
    image = Image.new("RGB", (400, 400), "white")
    ImageDraw.Draw(image).rounded_rectangle((60, 140, 340, 300), radius=10, fill=colour)
    return image


class NoGemini:
    """Any attempt to reach Gemini fails the test."""

    def __init__(self, test):
        self.test = test

    def __call__(self, *args, **kwargs):
        self.test.fail("White Background must never contact Gemini")


class WhitePipelineRules(unittest.TestCase):
    def test_both_photos_cut_off_asks_for_a_complete_photo(self):
        cropped = jpeg(vase(cut_top=True))
        with self.assertRaises(wp.WhiteFailure) as ctx:
            wp.make_view([cropped, cropped], 1)
        self.assertEqual(ctx.exception.message, wp.MSG_INCOMPLETE)
        self.assertTrue(client_messages.is_client_safe(ctx.exception.message))

    def test_cut_off_first_photo_uses_the_complete_second_photo(self):
        cropped = jpeg(vase(cut_top=True))
        complete = jpeg(vase(colour=(140, 60, 60)))
        content, mode, state, report = wp.make_view([cropped, complete], 1)
        self.assertEqual(mode, "photo-front")
        with Image.open(BytesIO(content)) as im:
            ys, xs = np.nonzero(np.asarray(im.convert("L")) < 200)
            r, g, b = im.getpixel((int(xs.mean()), int(ys.mean())))
        self.assertGreater(r, b)                       # the complete (red) product, not the cut-off one
        self.assertEqual(report["real_views"], 1)

    def test_second_photo_of_the_same_view_is_not_counted_twice(self):
        photo = vase()
        refs = [wp.prepare(jpeg(photo)), wp.prepare(jpeg(photo.transpose(Image.Transpose.FLIP_LEFT_RIGHT)))]
        hero, real, generated = wp.plan(refs)
        self.assertEqual(real, [0])
        self.assertEqual(generated, ["three_quarter", "side", "high_angle"])

    def test_different_second_photo_is_a_real_view(self):
        refs = [wp.prepare(jpeg(vase())), wp.prepare(jpeg(other_view()))]
        hero, real, generated = wp.plan(refs)
        self.assertEqual(real, [0, 1])
        self.assertEqual(generated, ["three_quarter", "side"])

    def test_tilted_phone_photo_is_levelled(self):
        ref = wp.prepare(jpeg(vase(angle=6.0)))
        self.assertGreater(abs(ref.report["tilt_corrected_degrees"]), 3.0)
        self.assertGreater(wp._mirror_iou(ref.rgba.getchannel("A")), 0.9)

    def test_asymmetric_product_keeps_its_pose(self):
        image = Image.new("RGB", (400, 400), "white")
        draw = ImageDraw.Draw(image)
        draw.rectangle((120, 80, 200, 330), fill=(60, 60, 60))           # a jug: body + handle on one side
        draw.ellipse((190, 140, 290, 260), outline=(60, 60, 60), width=18)
        ref = wp.prepare(jpeg(image.rotate(4, fillcolor="white")))
        self.assertEqual(ref.report["tilt_corrected_degrees"], 0.0)

    def test_cable_glued_to_the_product_is_removed(self):
        alpha = Image.new("L", (600, 600), 0)
        draw = ImageDraw.Draw(alpha)
        draw.rectangle((220, 120, 380, 480), fill=255)                   # the product
        draw.line((0, 470, 600, 410), fill=255, width=5)                 # a cable lying across it
        cleaned, removed = wp._remove_thin_debris(alpha)
        m = np.asarray(cleaned) >= 128
        self.assertGreaterEqual(removed, 1)
        self.assertFalse(m[:, :200].any() or m[:, 400:].any())
        self.assertGreater(m[120:480, 220:380].mean(), 0.97)

    def test_slim_product_parts_are_not_treated_as_debris(self):
        alpha = Image.new("L", (600, 600), 0)
        draw = ImageDraw.Draw(alpha)
        draw.ellipse((200, 380, 400, 470), fill=255)                     # base
        draw.rectangle((290, 100, 310, 400), fill=255)                   # slim stem (20 px)
        cleaned, removed = wp._remove_thin_debris(alpha)
        self.assertEqual(removed, 0)
        self.assertTrue((np.asarray(cleaned)[150:350, 295:305] >= 128).all())

    def test_two_material_product_is_not_relit(self):
        image = Image.new("RGB", (500, 400), "white")
        draw = ImageDraw.Draw(image)
        draw.rectangle((60, 150, 260, 250), fill=(60, 40, 25))            # dark wooden handle
        draw.ellipse((240, 120, 440, 280), fill=(205, 180, 110))          # bright brass bowl
        rgba = image.convert("RGBA")
        mask = Image.new("L", image.size, 0)
        ImageDraw.Draw(mask).rectangle((60, 120, 440, 280), fill=255)
        arr = np.asarray(image)
        mask = Image.fromarray(((arr.mean(axis=2) < 240) * 255).astype(np.uint8))
        rgba.putalpha(mask)
        out, amount = wp._even_light(rgba)
        self.assertEqual(amount, 0.0)

    def test_client_messages_are_plain(self):
        for message in [wp.MSG_INCOMPLETE, wp.MSG_UNREADABLE, wp.MSG_UNAVAILABLE, *wp.MSG_ANGLE.values()]:
            self.assertTrue(client_messages.is_client_safe(message), message)


class WhiteStudioRoute(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {
            "GEMINI_API_KEY": "", "GOOGLE_API_KEY": "", "DEMAISON_LOW_MEMORY": "1",
            "DEMAISON_VIEW_RENDERER_URL": "http://renderer.test", "DEMAISON_VIEW_RENDERER_TOKEN": "x" * 24,
        }))
        self.enterContext(patch.object(auth, "current_user", return_value={"username": "test"}))
        self.record = self.enterContext(patch.object(studio_generator, "maison_record"))
        self.store = self.enterContext(patch.object(image_history, "_store"))
        self.connect = self.enterContext(patch.object(gemini_client, "connect", side_effect=NoGemini(self)))
        from google import genai
        self.enterContext(patch.object(genai, "Client", side_effect=NoGemini(self)))
        self.client = TestClient(app, headers={"Origin": "http://localhost:5173"})
        self.addCleanup(self.client.close)
        self.photo = jpeg(vase())

    def post(self, variation, files=None, **extra):
        files = files or [("files", ("product.jpg", self.photo, "image/jpeg"))]
        return self.client.post("/api/studio/white", data={"variation": variation, **extra}, files=files)

    def test_mirrored_or_copied_view_is_refused(self):
        def mirror_renderer(rgba, names):
            flipped = rgba.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
            return {n: (flipped, {"engine": "fake"}) for n in names}, {}, "fake", {}
        with patch.object(vr, "render_views", side_effect=mirror_renderer):
            result = self.post(2)
        self.assertEqual(result.status_code, 422)
        message = result.json()["detail"]["message"]
        self.assertEqual(message, wp.MSG_ANGLE["three_quarter"])
        self.assertTrue(client_messages.is_client_safe(message))
        self.store.assert_not_called()                 # failures never enter Generated Images

    def test_renderer_decline_gives_the_angle_message(self):
        def declining(rgba, names):
            return {}, {n: "not rotationally symmetric" for n in names}, "lathe", {}
        with patch.object(vr, "render_views", side_effect=declining):
            result = self.post(3)
        self.assertEqual(result.status_code, 422)
        self.assertEqual(result.json()["detail"]["message"], wp.MSG_ANGLE["side"])

    def test_renderer_offline_gives_one_clear_message(self):
        with patch.object(vr, "render_views", side_effect=vr.RendererUnavailable("connection refused")):
            result = self.post(4)
        self.assertEqual(result.status_code, 422)
        message = result.json()["detail"]["message"]
        self.assertTrue(client_messages.is_client_safe(message))
        self.assertNotIn("renderer", message.lower())

    def test_corrupt_reference_returns_a_photo_message(self):
        corrupt = [("files", ("broken.jpg", b"unreadable", "image/jpeg"))]
        response = self.post(1, files=corrupt)
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json()["detail"]["message"], wp.MSG_UNREADABLE)
        self.store.assert_not_called()

    def test_corrupt_first_reference_keeps_usable_second_photo(self):
        files = [("files", ("broken.jpg", b"unreadable", "image/jpeg")),
                 ("files", ("complete.jpg", self.photo, "image/jpeg"))]
        response = self.post(1, files=files)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["X-DeMaison-White-Mode"], "photo-front")

    def test_every_variation_and_regeneration_stays_off_gemini(self):
        def renderer(rgba, names):
            views = {}
            for name in names:
                width = {"three_quarter": 120, "side": 90, "high_angle": 140}[name]
                view = Image.new("RGBA", (width + 40, 300), (0, 0, 0, 0))
                ImageDraw.Draw(view).ellipse((20, 10, 20 + width, 290), fill=(70, 90, 140, 255))
                views[name] = (view, {"engine": "fake", "view": name})
            return views, {}, "fake", {}
        with patch.object(vr, "render_views", side_effect=renderer):
            for regeneration in ("false", "true"):
                for variation in (1, 2, 3, 4):
                    result = self.post(variation, regeneration=regeneration)
                    self.assertEqual(result.status_code, 200, result.text)
                    self.assertEqual(self.record.call_args.kwargs["provider_calls"], [])
        self.connect.assert_not_called()


if __name__ == "__main__":
    unittest.main()
