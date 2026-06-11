#!/usr/bin/env python
"""Retry fetching only failed Hall of Fame racers.

This script reads hall_of_fame_failed_racers.json, retries only those usernames,
adds successful retries into hall_of_fame_racers.json, and rewrites the failed
file with only the users that still failed.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
FAILED_PATH = ROOT / "hall_of_fame_failed_racers.json"

# Ensure project root is importable when running this script directly.
sys.path.insert(0, str(ROOT))

from backend.hall_of_fame_fetcher import fetch_and_add_many_users


def _load_failed_payload() -> dict[str, Any]:
    if not FAILED_PATH.exists():
        return {"failed_racers": []}

    try:
        with FAILED_PATH.open("r", encoding="utf-8") as f:
            payload = json.load(f)
            if isinstance(payload, dict):
                return payload
    except Exception:
        pass

    return {"failed_racers": []}


def _extract_usernames(payload: dict[str, Any]) -> list[str]:
    failed_items = payload.get("failed_racers", [])
    usernames: list[str] = []
    seen: set[str] = set()

    if isinstance(failed_items, list):
        for item in failed_items:
            if isinstance(item, dict):
                username = str(item.get("username") or "").strip()
            else:
                username = str(item or "").strip()
            if not username:
                continue
            key = username.lower()
            if key in seen:
                continue
            seen.add(key)
            usernames.append(username)

    return usernames


def _save_failed(user_errors: list[dict[str, Any]]) -> None:
    payload = {
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "failed_racers": user_errors,
        "total_failed": len(user_errors),
    }
    with FAILED_PATH.open("w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=True, indent=2)


def main() -> int:
    failed_payload = _load_failed_payload()
    usernames = _extract_usernames(failed_payload)

    if not usernames:
        print("No failed racers to retry.")
        return 0

    print(f"Retrying {len(usernames)} failed racer(s)...")

    # Force retry for all failed racers regardless of existing cache rows.
    result = fetch_and_add_many_users(usernames, already_in_cache=set())

    remaining_errors = list(result.get("errors", []))
    remaining_warnings = [
        {
            "username": item.get("username"),
            "error": item.get("reason"),
            "stage": "warning",
        }
        for item in result.get("warnings", [])
    ]

    still_failed = remaining_errors + remaining_warnings
    _save_failed(still_failed)

    added = len(result.get("added", []))
    still_failed_count = len(still_failed)

    print(f"Retry complete. Added/updated: {added}. Still failed: {still_failed_count}.")
    print(f"Updated failed list: {FAILED_PATH}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
