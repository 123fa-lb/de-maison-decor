"""Gemini spend and starting balance regressions."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest import TestCase
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from backend import auth, usage
from backend.main import app


def call(model, **tokens):
    return {"model": model, "input_tokens": 0, "output_tokens": 0,
            "text_output_tokens": 0, "thinking_tokens": 0, "images": 0, **tokens}


def image_row(timestamp):
    return {"_id": timestamp, "created_at": timestamp, "sku": "Lamp", "category": "white",
            "model": "gemini-3.1-flash-image", "success": True,
            "provider_calls": [call("gemini-3.1-flash-image", input_tokens=800, output_tokens=1680,
                                    image_output_tokens=1680, images=1),
                               call("gemini-3.5-flash-lite", input_tokens=500, output_tokens=100,
                                    thinking_tokens=20)]}


class CostTests(TestCase):
    def test_provider_tokens_account_for_image_and_review(self):
        self.assertEqual(usage.cost_usd(image_row("now")), (Decimal("0.10165"), False))

    def test_billed_retry_is_added_and_explicit_rejection_is_not_charged(self):
        row = image_row("now")
        row["success"] = False
        row["provider_calls"] += [row["provider_calls"][0], call("gemini-3.1-flash-image", rejected=True)]
        self.assertEqual(usage.cost_usd(row), (Decimal("0.20285"), False))

    def test_unknown_provider_usage_keeps_known_cost_partial(self):
        row = image_row("now")
        row["provider_calls"].append(call("unknown"))
        total, partial = usage.cost_usd(row)
        self.assertEqual(total, Decimal("0.10165"))
        self.assertTrue(partial)

    def test_dimension_and_empty_provider_calls_cost_zero(self):
        for row in ({"model": "local-dimension"}, {"model": "gemini-3.1-flash-image", "provider_calls": []}):
            self.assertEqual(usage.cost_usd(row), (Decimal(0), False))


class CreditReportTests(TestCase):
    def test_nine_images_debit_checkpoint_without_charging_older_images_again(self):
        now = datetime.now(timezone.utc)
        old_rows = [image_row((now - timedelta(hours=1)).isoformat())]
        new_rows = [image_row((now + timedelta(seconds=i + 1)).isoformat()) for i in range(9)]
        db = MagicMock()
        settings = {}

        def store_checkpoint(query, patch, upsert):
            settings.update(patch["$set"])

        def usage_after(query):
            cutoff = query["created_at"]["$gte"]
            return [r for r in old_rows + new_rows if r["created_at"] >= cutoff]

        db.studio_settings.update_one.side_effect = store_checkpoint
        db.studio_settings.find_one.side_effect = lambda _: settings or None
        db.image_usage.find.side_effect = usage_after
        with patch.object(auth, "current_user", return_value={"username": "test"}), \
                patch.object(usage, "database", return_value=db), TestClient(app) as client:
            saved = client.put("/api/maison/credits", json={"starting_balance_inr": "5090", "usd_inr": "90"},
                               headers={"Origin": "http://localhost:5173"})
            report = client.get("/api/maison/report?days=30")
        self.assertEqual(saved.status_code, 200)
        self.assertEqual(report.status_code, 200)
        data = report.json()
        self.assertEqual(data["credits"]["starting_balance_inr"], 5090)
        self.assertEqual(data["credits"]["spend_since_checkpoint_inr"], 82.34)
        self.assertEqual(data["credits"]["estimated_balance_inr"], 5007.66)
        self.assertEqual(data["skus"][0]["images"], 10)
        self.assertEqual(data["skus"][0]["estimated_cost_inr"], 91.48)
