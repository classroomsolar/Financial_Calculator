"""The clock times of the morning chain (Batch 1, register D215, gap G385): one file, one switch.

website/data/day_times.json holds two sets, "early" (the list on the site by 09:00 IST) and "old" (about 10:40), and
"active" names the one in force. It lies in website/data because the website and the three Apps Script projects read
the same file. A broken file stops the caller with a clear error; the tests read it on every pull request.
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

FILE = Path(__file__).resolve().parents[2] / "website" / "data" / "day_times.json"
TEXT_KEYS = ("list_by_text", "papers_by_text")
CLOCK_KEYS = ("reader_start", "reminder", "first_facts", "last_reading", "final_list", "open_check", "open_check_until", "morning_from", "cron_from", "backup", "reader_alert",
              "list_due", "watch", "health_check", "health_mail")


def load(path=FILE, name: str | None = None) -> dict:
    """The active set (or the set `name`): every clock time as dt.time, the other keys as they stand."""
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    raw = doc["sets"][name or doc["active"]]
    return {k: dt.time.fromisoformat(v) if k in CLOCK_KEYS else v for k, v in raw.items()}


T = load()


def plus(t: dt.time, minutes: int) -> tuple[int, int]:
    """(hour, minute) `minutes` after the clock time t, on the same day."""
    m = t.hour * 60 + t.minute + minutes
    return m // 60, m % 60
