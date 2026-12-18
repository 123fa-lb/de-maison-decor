"""Regression coverage for generation, quality checks, usage, and image history."""

import base64
import json
import os
import unittest
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient
from google import genai
from google.genai import types
from PIL import Image, ImageDraw

from backend import auth, image_history
from backend.main import app
from backend.services import client_messages, gemini_client, studio_generator
from backend.services.closeup_crop import is_uncropped_white_set, reframe_white_set
from backend.services.closeup_multi import build_auto_closeup_prompt, build_multi_closeup_prompt
from backend.services.infographic_prompt import build_infographic_prompt
from backend.services.lifestyle_scale import build_lifestyle_prompt, evaluate_result
from backend.services.photo_finish import FINISHING, clean_incidental_specks


CLOSEUP_PASS = {"identity": "pass", "framing": "pass", "group": "pass", "background": "pass", "finish": "pass"}


def product_photo(color, box=(104, 94, 290, 300), set_photo=False):
    image = Image.new("RGB", (400, 400), "white")
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle(box, radius=18, fill=color)
    if set_photo:
        draw.rounded_rectangle((315, 130, 365, 310), radius=12, fill="saddlebrown")
    output = BytesIO()
    image.save(output, "JPEG", quality=95)
    return output.getvalue()


def response_for(part):
    return types.GenerateContentResponse(
        candidates=[types.Candidate(content=types.Content(role="model", parts=[part]))],
        usage_metadata=types.GenerateContentResponseUsageMetadata(prompt_token_count=12, candidates_token_count=20),
    )


class CatalogQualityTests(unittest.TestCase):
    def setUp(self):
        self.photo = product_photo("dimgray")
        self.output = product_photo("sienna", (86, 116, 320, 264))
        self.model_calls = []
        self.replies = []
        self.enterContext(patch.dict(os.environ, {
            "GEMINI_API_KEY": "offline-fixture", "DEMAISON_QA_RETRY": "0", "DEMAISON_LOW_MEMORY": "1",
            "DEMAISON_CLOSEUP_ANALYSIS": "0", "DEMAISON_PRODUCT_COUNT": "1", "DEMAISON_CLOSEUP_INCLUDE_FULL_REFS": "0",
        }))
        self.enterContext(patch.object(auth, "current_user", return_value={"username": "test"}))
        self.record = self.enterContext(patch.object(studio_generator, "maison_record"))
        self.store = self.enterContext(patch.object(image_history, "_store"))
        self.connect = self.enterContext(patch.object(gemini_client, "connect", return_value=SimpleNamespace(
            models=SimpleNamespace(generate_content=self.generate_content), close=lambda: None,
        )))
        self.client = TestClient(app, headers={"Origin": "http://localhost:5173"})
        self.addCleanup(self.client.close)

    def generate_content(self, **kwargs):
        self.model_calls.append(kwargs)
        self.assertTrue(self.replies, "Unexpected Gemini call")
        value = self.replies.pop(0)
        if isinstance(value, bytes):
            return response_for(types.Part.from_bytes(data=value, mime_type="image/jpeg"))
        return response_for(types.Part.from_text(text=json.dumps(value)))

    def submit(self, category, source=None, **options):
        files = [("files", ("product.jpg", source or self.photo, "image/jpeg"))]
        return self.client.post("/api/studio/generate", data={"category": category, **options}, files=files)

    def assert_rejected(self, response):
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json(), {"detail": client_messages.GENERATION_FAILED})
        self.assertFalse(self.record.call_args.args[3])
        self.store.assert_not_called()

    def test_white_four_camera_views_use_gemini_and_are_archived(self):
        views = ("Front view", "Three-quarter view", "Side view", "High-angle view")
        modes = ("gemini-front", "gemini-three-quarter", "gemini-side", "gemini-high-angle")
        for variation, (view, mode) in enumerate(zip(views, modes), 1):
            with self.subTest(mode=mode):
                self.replies = [self.output, {"identity": "pass", "view": "pass", "finish": "pass"}]
                result = self.submit("white", variation=variation)
                self.assertEqual(result.status_code, 200, result.text[:200] if not result.is_success else "")
                self.assertEqual(result.headers["X-DeMaison-White-Mode"], mode)
                self.assertEqual(result.headers["X-DeMaison-History"], "saved")
                generate, review = self.model_calls[-2:]
                self.assertEqual(generate["model"], gemini_client.DEFAULT_WHITE_IMAGE_MODEL)
                self.assertEqual(generate["config"].image_config.image_size, "2K")
                self.assertIn(view.upper(), generate["contents"][0].parts[-1].text)
                self.assertIn("Correct camera roll", generate["contents"][0].parts[-1].text)
                self.assertEqual(review["model"], gemini_client.analysis_model())
                self.assertEqual(len(self.record.call_args.kwargs["provider_calls"]), 2)
        self.assertEqual(self.store.call_count, 4)

    def test_white_retries_a_duplicate_and_review_compares_camera_views(self):
        previous = product_photo("sienna", (86, 116, 320, 264))
        replacement = product_photo("sienna", (118, 76, 267, 340))
        self.replies = [previous, replacement, {"identity": "pass", "view": "pass", "finish": "pass", "distinct": "pass"}]
        files = [("files", ("product.jpg", self.photo, "image/jpeg")),
                 ("white_comparisons", ("prior.jpg", previous, "image/jpeg"))]
        with patch.dict(os.environ, {"DEMAISON_QA_RETRY": "1"}):
            result = self.client.post("/api/studio/generate", data={"category": "white", "variation": 2}, files=files)
        self.assertEqual(result.status_code, 200, result.text[:200] if not result.is_success else "")
        self.assertEqual(len(self.model_calls), 3)
        parts = self.model_calls[-1]["contents"][0].parts
        self.assertIn("prior White outputs", parts[-1].text)
        self.assertEqual(len(self.record.call_args.kwargs["provider_calls"]), 3)
        self.store.assert_called_once()

    def test_legacy_white_routes_use_gemini(self):
        for path in ("/api/studio/white", "/api/maison/generate", "/api/generate/white", "/api/white-test"):
            with self.subTest(path=path):
                self.replies = [self.output, {"identity": "pass", "view": "pass", "finish": "pass"}]
                field = "files" if path == "/api/studio/white" else "file"
                result = self.client.post(path, data={"category": "white"},
                                          files={field: ("product.jpg", self.photo, "image/jpeg")})
                self.assertEqual(result.headers.get("X-DeMaison-White-Mode"), "gemini-front")
                self.assertEqual(result.headers.get("X-DeMaison-History"), "saved")

    def test_white_requires_provider_and_leaves_no_history_when_unavailable(self):
        with patch.dict(os.environ, {"GEMINI_API_KEY": "", "GOOGLE_API_KEY": ""}):
            response = self.submit("white", variation=2)
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json(), {"detail": client_messages.GENERATION_FAILED})
        self.connect.assert_not_called()
        self.store.assert_not_called()

    def test_white_uses_a_readable_second_reference(self):
        self.replies = [self.output, {"identity": "pass", "view": "pass", "finish": "pass"}]
        files = [("files", ("broken.jpg", b"not an image", "image/jpeg")),
                 ("files", ("complete.jpg", self.photo, "image/jpeg"))]
        result = self.client.post("/api/studio/generate", data={"category": "white"}, files=files)
        self.assertEqual(result.status_code, 200)
        self.assertEqual(len(self.model_calls[0]["contents"][0].parts), 2)

    def test_overlapping_set_is_found_by_analysis_when_local_count_sees_one_shape(self):
        """DEMAISON_CLOSEUP_AUTOSET_V6: no manual switch; Gemini decides single vs set and still makes the image."""
        from backend.services import closeup_multi
        single = SimpleNamespace(count=1, confident=True, is_set=False, cropped_set=False, seller_count=0,
                                 reason="one merged shape")
        self.replies = [
            {"product_scope": "set", "visible_items": 3, "feature_description": "twisted bronze handles"},
            self.output,
            CLOSEUP_PASS,
        ]
        with patch.dict(os.environ, {"DEMAISON_CLOSEUP_ANALYSIS": "1"}), \
                patch.object(closeup_multi, "count_reference_products", return_value=single):
            result = self.submit("closeup")
        self.assertEqual(result.status_code, 200)
        self.assertEqual(len(self.model_calls), 3)
        self.assertIn("overlap", self.model_calls[0]["contents"][0].parts[-1].text)
        image_prompt = self.model_calls[1]["contents"][0].parts[-1].text
        self.assertIn("SET of real products", image_prompt)
        self.assertIn("twisted bronze handles", image_prompt)
        self.connect.assert_called()

    def test_single_product_closeup_without_set_evidence_lets_gemini_decide(self):
        self.replies = [self.output, CLOSEUP_PASS]
        result = self.submit("closeup")
        self.assertEqual(result.status_code, 200)
        self.assertIn("If the photos show a set", self.model_calls[0]["contents"][0].parts[-1].text)

    def test_multi_closeup_uses_group_crop_and_rejects_catalog_framing(self):
        self.replies = [
            {"product_scope": "set", "visible_items": 2, "image_index": 0,
             "box_2d": [330, 240, 560, 925], "feature_description": "ribbed edges and brown glaze"},
            self.output,
            {**CLOSEUP_PASS, "framing": "fail"},
        ]
        with patch.dict(os.environ, {"DEMAISON_CLOSEUP_ANALYSIS": "1", "DEMAISON_PRODUCT_COUNT": "0"}):
            result = self.submit("closeup", source=product_photo("dimgray", set_photo=True))

        self.assert_rejected(result)
        self.assertEqual(len(self.model_calls), 3)
        image_parts = self.model_calls[1]["contents"][0].parts
        self.assertEqual(len(image_parts), 2)
        self.assertIn("real tight crop", image_parts[-1].text)
        self.assertIn("ribbed edges and brown glaze", image_parts[-1].text)
        self.assertIn("grouped close-up", self.model_calls[2]["contents"][0].parts[-1].text)

    def test_infographic_transcription_catches_typo_even_with_positive_flags(self):
        self.replies = [self.output, {
            "identity": "pass", "spelling": "pass", "copy": "pass", "claims": "pass", "layout": "pass", "finish": "pass",
            "visible_text": "ONYX LAMP NATURAL FISFIURES",
        }]

        self.assert_rejected(self.submit("infographic", infographic_text="Onyx Lamp\nNatural Fissures"))
        self.assertEqual(self.model_calls[0]["config"].image_config.aspect_ratio, "1:1")

    def test_uncertain_review_keeps_generated_result_available(self):
        self.replies = [self.output, {**CLOSEUP_PASS, "framing": "uncertain"}]

        response = self.submit("closeup")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["X-DeMaison-Review"], "review")
        self.assertEqual(response.headers["X-DeMaison-QA"], "review_unavailable")
        self.assertNotIn("X-DeMaison-Client-Message", response.headers)
        self.assertEqual(response.headers["X-DeMaison-History"], "saved")
        self.assertEqual(len(self.model_calls), 2)

    def test_uncertainty_does_not_cancel_a_confirmed_defect(self):
        self.replies = [self.output, {**CLOSEUP_PASS, "identity": "fail", "framing": "uncertain"}]
        self.assert_rejected(self.submit("closeup"))

    def test_uses_current_model_and_keeps_image_if_review_returns_404(self):
        requests = []

        def provider(request):
            model = request.url.path.split("/models/")[-1].split(":")[0]
            requests.append((model, json.loads(request.content)["generationConfig"]))
            if model == "gemini-2.5-flash-image":
                return httpx.Response(200, json={"candidates": [{"content": {"role": "model", "parts": [{
                    "inlineData": {"mimeType": "image/jpeg", "data": base64.b64encode(self.output).decode()},
                }]}}]})
            return httpx.Response(404, json={"error": {"code": 404, "status": "NOT_FOUND"}})

        client = genai.Client(api_key="offline-fixture", vertexai=False, http_options=types.HttpOptions(
            httpx_client=httpx.Client(transport=httpx.MockTransport(provider)),
        ))
        self.connect.return_value = client
        with patch.dict(os.environ, {"GEMINI_ANALYSIS_MODEL": "models/gemini-2.5-flash"}):
            response = self.submit("closeup")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["X-DeMaison-Review"], "review")
        self.assertEqual(response.headers["X-DeMaison-History"], "saved")
        self.assertEqual([model for model, _ in requests], ["gemini-2.5-flash-image", "gemini-3.5-flash-lite"])
        review_config = requests[1][1]
        self.assertNotIn("temperature", review_config)
        self.assertEqual(review_config["responseJsonSchema"]["properties"]["framing"]["enum"],
                         ["pass", "fail", "uncertain"])

    def test_corrective_retry_requires_a_pass_and_counts_all_four_calls(self):
        first = {**CLOSEUP_PASS, "identity": "fail", "framing": "fail"}
        second = {**first, "identity": "pass"}
        self.replies = [self.output, first, self.output, second]
        with patch.dict(os.environ, {"DEMAISON_QA_RETRY": "1"}):
            self.assert_rejected(self.submit("closeup"))
        self.assertEqual(len(self.record.call_args.kwargs["provider_calls"]), 4)
        self.assertIn("Move much closer", self.model_calls[2]["contents"][0].parts[-1].text)

    def test_unavailable_retry_review_never_releases_original_confirmed_defect(self):
        first = {**CLOSEUP_PASS, "identity": "fail"}
        self.replies = [self.output, first, self.output, {}]
        with patch.dict(os.environ, {"DEMAISON_QA_RETRY": "1"}):
            self.assert_rejected(self.submit("closeup"))

    def test_default_corrective_retry_archives_only_the_passing_result(self):
        first = {**CLOSEUP_PASS, "framing": "fail"}
        improved = product_photo("sienna", (0, 85, 340, 300))
        self.replies = [self.output, first, improved, {**first, "framing": "pass"}]
        with patch.dict(os.environ):
            del os.environ["DEMAISON_QA_RETRY"]
            result = self.submit("closeup")

        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.headers["X-DeMaison-History"], "saved")
        self.store.assert_called_once()
        self.assertEqual(self.store.call_args.args[0], result.content)
        self.assertTrue(self.record.call_args.args[3])
        self.assertEqual(len(self.record.call_args.kwargs["provider_calls"]), 4)

    def test_closeup_room_and_surface_artifacts_receive_targeted_correction(self):
        first = {**CLOSEUP_PASS, "background": "fail", "finish": "fail"}
        self.replies = [self.output, first, self.output, CLOSEUP_PASS]
        with patch.dict(os.environ, {"DEMAISON_QA_RETRY": "1"}):
            response = self.submit("closeup")

        self.assertEqual(response.status_code, 200)
        retry_prompt = self.model_calls[2]["contents"][0].parts[-1].text
        self.assertIn("Replace the whole room and staging with seamless white", retry_prompt)
        self.assertIn("remove visible dust, specks, smudges", retry_prompt)
        self.store.assert_called_once()

    def test_single_closeup_uses_feature_crop_without_copying_original_scene(self):
        feature = {"feature_name": "rim and embossed trim", "feature_description": "dark trim on a brown rim",
                   "image_index": 0, "box_2d": [230, 250, 470, 740]}
        self.replies = [self.output, CLOSEUP_PASS]
        with patch.dict(os.environ, {"DEMAISON_CLOSEUP_ANALYSIS": "1"}), \
             patch.object(studio_generator, "analyze_feature", return_value=feature):
            response = self.submit("closeup")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["X-Closeup-Mode"], "crop-only")
        generation = self.model_calls[0]["contents"][0].parts
        review = self.model_calls[1]["contents"][0].parts
        self.assertEqual(len(generation), 2)
        self.assertIn("rim and embossed trim", generation[-1].text)
        self.assertIn("Remove the reference room", generation[-1].text)
        self.assertNotEqual(review[0].inline_data.data, generation[0].inline_data.data)

    def test_full_set_is_reframed_before_review_with_paid_retry_disabled(self):
        wide = product_photo("dimgray", set_photo=True)
        self.replies = [wide, CLOSEUP_PASS]

        result = self.submit("closeup", source=wide, set_count="2")

        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.headers["X-DeMaison-History"], "saved")
        self.assertEqual(len(self.model_calls), 2)
        self.assertEqual([c["images"] for c in self.record.call_args.kwargs["provider_calls"]], [1, 0])
        with Image.open(BytesIO(wide)) as initial, Image.open(BytesIO(result.content)) as final:
            self.assertTrue(is_uncropped_white_set(initial))
            self.assertFalse(is_uncropped_white_set(final))
            self.assertEqual(final.size, initial.size)

    def test_no_safe_crop_keeps_wide_shot_blocked(self):
        image = Image.new("RGB", (400, 400), "white")
        draw = ImageDraw.Draw(image)
        draw.ellipse((9, 9, 69, 69), fill="dimgray")
        draw.ellipse((330, 330, 392, 392), fill="saddlebrown")
        self.assertTrue(is_uncropped_white_set(image))
        self.assertIsNone(reframe_white_set(image))
        buf = BytesIO()
        image.save(buf, "JPEG")
        wide = buf.getvalue()
        self.replies = [wide]

        self.assert_rejected(self.submit("closeup", source=wide, set_count="2"))
        self.assertEqual(len(self.model_calls), 1)

    def test_single_and_multi_dimension_do_not_contact_provider(self):
        icon = product_photo("dimgray", set_photo=True)
        items = json.dumps([{"name": "Item A", "length": "20", "width": "8"},
                            {"name": "Item B", "length": "16", "width": "5"}])
        for category, data in (("dimension", {"width": "32"}),
                               ("dimension", {"source": icon, "items_json": items})):
            with self.subTest(category=category, data=list(data)):
                result = self.submit(category, **data)
                self.assertEqual(result.status_code, 200, result.text[:300] if not result.is_success else "")
                self.assertEqual(result.headers["X-DeMaison-History"], "saved")
                self.assertEqual(self.record.call_args.kwargs["provider_calls"], [])
        self.connect.assert_not_called()


class PhotoFinishingTests(unittest.TestCase):
    def test_set_framing_uses_observed_features_for_different_materials(self):
        for description in ("woven fibres and stitched rims", "bevelled glass and clear edges", "brushed metal joints"):
            with self.subTest(description=description):
                prompt = build_multi_closeup_prompt(feature_description=description, visible_items=3)
                self.assertIn(description, prompt)
                self.assertIn("all 3 real pieces", prompt)
                self.assertNotIn("cutlery", prompt.lower())
        self.assertNotIn("cutlery", build_auto_closeup_prompt().lower())

    def test_shared_finishing_rules_cover_each_generated_category(self):
        for prompt in (build_auto_closeup_prompt(), build_lifestyle_prompt(), build_infographic_prompt()):
            self.assertIn(FINISHING, prompt)
        verdict = evaluate_result({"surface_artifacts": True, "confidence": 0.9}, {})
        self.assertIn("incidental marks and glare", verdict["correction"])

    def test_flat_speck_is_removed_and_real_surface_marks_remain(self):
        photo = Image.new("RGB", (384, 384), (160, 115, 90))
        draw = ImageDraw.Draw(photo)
        draw.rectangle((81, 81, 83, 83), fill=(54, 42, 35))
        draw.rectangle((160, 30, 163, 240), fill=(96, 63, 42))
        draw.ellipse((270, 280, 311, 328), fill=(134, 91, 64))

        finished, count = clean_incidental_specks(photo)
        self.assertEqual(count, 1)
        self.assertEqual(finished.getpixel((82, 82)), (160, 115, 90))
        self.assertEqual(finished.getpixel((161, 120)), photo.getpixel((161, 120)))
        self.assertEqual(finished.getpixel((285, 302)), photo.getpixel((285, 302)))

    def test_shallow_scratch_removal_preserves_real_lines(self):
        photo = Image.new("RGB", (384, 384), (160, 115, 90))
        draw = ImageDraw.Draw(photo)
        draw.line((80, 80, 91, 80), fill=(208, 172, 150))
        draw.line((140, 100, 152, 100), fill=(86, 71, 65))
        draw.line((181, 81, 246, 81), fill=(208, 172, 150))

        finished, count = clean_incidental_specks(photo, minor_scratches=True)
        self.assertEqual(count, 1)
        self.assertEqual(finished.getpixel((85, 80)), (160, 115, 90))
        self.assertEqual(finished.getpixel((145, 100)), photo.getpixel((145, 100)))
        self.assertEqual(finished.getpixel((201, 81)), photo.getpixel((201, 81)))

    def test_edge_cropped_set_can_pass_local_framing_check(self):
        with Image.open(BytesIO(product_photo("dimgray", (0, 94, 290, 300), set_photo=True))) as photo:
            self.assertFalse(is_uncropped_white_set(photo))
            self.assertIsNone(reframe_white_set(photo))

    def test_history_keeps_white_variant_and_expires_after_thirty_days(self):
        with patch.object(image_history, "database"), patch.object(image_history, "GridFSBucket") as gridfs:
            image_history._store(b"image", "sku", "white", "view-side")
        metadata = gridfs.return_value.upload_from_stream.call_args.kwargs["metadata"]
        self.assertEqual(metadata["white_mode"], "view-side")
        self.assertEqual((metadata["expires_at"] - metadata["created_at"]).total_seconds(), 30 * 24 * 60 * 60)
