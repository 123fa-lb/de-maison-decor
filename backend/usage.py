"""Record provider usage per image in MongoDB and read older SQLite reports."""
import logging
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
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


def estimate_usd(row):
    if row["model"].startswith("local-"):
        return 0.0
    calls = row.get("provider_calls")
    if calls == []:
        return None
    if calls is None:
        if row["success"] and row["model"] == "gemini-2.5-flash-image" and row.get("input_tokens"):
            return round(0.039 + row["input_tokens"] * 0.30 / 1_000_000, 6)
        return None

    total = 0.0
    for call in calls:
        if call["input_tokens"] is None or call["output_tokens"] is None:
            return None
        input_cost = call["input_tokens"] * 0.30 / 1_000_000
        if call["model"] == "gemini-2.5-flash-image":
            if call["text_output_tokens"] is None:
                return None
            total += input_cost + call["text_output_tokens"] * 2.50 / 1_000_000 + call["images"] * 0.039
        elif call["model"] in ("gemini-2.5-flash", "gemini-3.5-flash-lite"):
            total += input_cost + (call["output_tokens"] + call["thinking_tokens"]) * 2.50 / 1_000_000
        else:
            return None
    return round(total, 6)
