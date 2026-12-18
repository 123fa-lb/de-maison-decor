"""Record provider usage per image in MongoDB and read older SQLite reports."""
import logging
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

from pymongo.errors import PyMongoError

from backend.auth import database

log = logging.getLogger(__name__)
LEGACY_DB = Path(__file__).resolve().parent / "maison_usage.db"


def record(sku, category, model, success, input_tokens=0, output_tokens=0, variation=1, *,
           regeneration=False, provider_calls=None):
    row = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "sku": sku, "category": category, "model": model, "success": bool(success),
        "input_tokens": input_tokens, "output_tokens": output_tokens, "variation": variation,
        "regeneration": regeneration, "provider_calls": provider_calls,
    }
    try:
        database().image_usage.insert_one(row)
    except (PyMongoError, RuntimeError) as exc:
        log.warning("Image usage could not be saved (%s)", type(exc).__name__)


def _legacy_rows(start=None, end=None):
    if not LEGACY_DB.is_file():
        return []
    with closing(sqlite3.connect(str(LEGACY_DB), timeout=5)) as con:
        con.row_factory = sqlite3.Row
        if not con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='usage'").fetchone():
            return []
        if start is None:
            rows = con.execute("SELECT * FROM usage").fetchall()
        else:
            rows = con.execute(
                "SELECT * FROM usage WHERE created_at>=? AND created_at<?", (start, end),
            ).fetchall()
    return [dict(row, _id=f"legacy-{row['id']}") for row in rows]


def rows_between(start, end):
    date_query = {"created_at": {"$gte": start, "$lt": end}}
    rows = list(database().image_usage.find(date_query))
    rows.extend(_legacy_rows(start, end))
    return sorted(rows, key=lambda row: row["created_at"], reverse=True)


def totals():
    counts = {}
    requests = successful = input_tokens = output_tokens = 0
    groups = {row["_id"]: row for row in database().image_usage.aggregate([{"$group": {
        "_id": "$category",
        "requests": {"$sum": 1},
        "successful": {"$sum": {"$cond": ["$success", 1, 0]}},
        "input_tokens": {"$sum": "$input_tokens"},
        "output_tokens": {"$sum": "$output_tokens"},
    }}])}
    for category, group in groups.items():
        requests += group["requests"]
        successful += group["successful"]
        input_tokens += group["input_tokens"]
        output_tokens += group["output_tokens"]
        if group["successful"]:
            counts[category] = group["successful"]
    for row in _legacy_rows():
        requests += 1
        input_tokens += row.get("input_tokens") or 0
        output_tokens += row.get("output_tokens") or 0
        if row["success"]:
            successful += 1
            category = row["category"]
            counts[category] = counts.get(category, 0) + 1
    return {
        "requests": requests, "successful": successful, "input_tokens": input_tokens,
        "output_tokens": output_tokens, "categories": counts,
    }


# Gemini standard API rates in USD per million tokens.
# https://ai.google.dev/gemini-api/docs/pricing
_RATE_TABLE = {
    "gemini-2.5-flash": ("0.30", "2.50", None),
    "gemini-3.5-flash-lite": ("0.30", "2.50", None),
    "gemini-2.5-flash-image": ("0.30", "2.50", "30"),
    "gemini-3.1-flash-image": ("0.50", "3.00", "60"),
    "gemini-3.1-flash-lite-image": ("0.25", "1.50", "30"),
    "gemini-3-pro-image": ("2.00", "12.00", "120"),
}
_RATES = {model: tuple(Decimal(rate) if rate is not None else None for rate in rates)
          for model, rates in _RATE_TABLE.items()}
_PER_MILLION = Decimal(1_000_000)
_DEFAULT_FX = Decimal("90")


def _model_id(value):
    return (value or "").removeprefix("models/").removesuffix("-preview")


def cost_usd(row):
    """Return known estimated spend and whether any call could not be priced."""
    total = Decimal(0)
    if (row.get("model") or "").startswith("local-"):
        return total, False
    calls = row.get("provider_calls")
    if calls is None:
        if row.get("success") and _model_id(row.get("model")) == "gemini-2.5-flash-image" and row.get("input_tokens"):
            return Decimal("0.039") + Decimal(row["input_tokens"]) * Decimal("0.30") / _PER_MILLION, True
        return total, True

    partial = False
    for call in calls:
        if call.get("rejected"):
            continue
        model = _model_id(call.get("model_version") or call.get("model"))
        rates = _RATES.get(model)
        if rates is None:
            partial = True
            continue
        input_rate, text_rate, image_rate = rates
        input_tokens = call.get("input_tokens")
        output_tokens = call.get("output_tokens")
        thinking_tokens = call.get("thinking_tokens") or 0
        if input_tokens is not None:
            total += input_tokens * input_rate / _PER_MILLION
        else:
            partial = True
        if image_rate is None:
            text_tokens = output_tokens
        else:
            text_tokens = call.get("text_output_tokens")
            images = call.get("images") or 0
            if images:
                image_tokens = call.get("image_output_tokens")
                if not image_tokens and output_tokens is not None and text_tokens is not None:
                    image_tokens = max(0, output_tokens - text_tokens)
                if image_tokens:
                    total += image_tokens * image_rate / _PER_MILLION
                elif model == "gemini-2.5-flash-image":
                    total += images * Decimal("0.039")
                else:
                    partial = True
        total += thinking_tokens * text_rate / _PER_MILLION
        if text_tokens is None:
            partial = True
        else:
            total += text_tokens * text_rate / _PER_MILLION
    return total, partial


def estimate_usd(row):
    total, partial = cost_usd(row)
    return None if partial and not total else round(float(total), 6)


def credits_settings():
    return database().studio_settings.find_one({"_id": "estimated_credits"}) or {}


def save_credit_checkpoint(balance_inr, usd_inr):
    checkpoint = {
        "balance_inr": str(balance_inr), "usd_inr": str(usd_inr),
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    database().studio_settings.update_one({"_id": "estimated_credits"}, {"$set": checkpoint}, upsert=True)
    return checkpoint


def fx_rate(settings):
    return Decimal(settings.get("usd_inr", _DEFAULT_FX))


def amount_inr(value):
    return float(round(value, 2))


def balance_estimate(settings):
    rate = fx_rate(settings)
    baseline = Decimal(settings["balance_inr"]) if settings else None
    known_spend = Decimal(0)
    unknown_requests = 0
    if settings:
        rows = database().image_usage.find({"created_at": {"$gte": settings["created_at"]}})
        for row in rows:
            amount, partial = cost_usd(row)
            known_spend += amount * rate
            unknown_requests += int(partial)
    return {
        "starting_balance_inr": amount_inr(baseline) if baseline is not None else None,
        "estimated_balance_inr": amount_inr(baseline - known_spend) if baseline is not None else None,
        "spend_since_checkpoint_inr": amount_inr(known_spend) if settings else None,
        "checkpoint_at": settings.get("created_at"), "usd_inr": float(rate),
        "requests_with_unpriced_usage": unknown_requests,
    }
