"""NR-3 (G175, G022 probe): the masked shape of NSE Board Meetings descriptions and the ASM probe line.

The shape keeps only date-like tokens (digits -> 9, letters -> A / a) and the one word before each, plus the
meeting-date rule's own verdict - never any other text of NSE's description (D108 (5), D118 (7))."""
from __future__ import annotations

import datetime as dt
import json
import sys
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
REPO = ENGINE.parent
sys.path.insert(0, str(ENGINE))

from news import filings_build as fb  # noqa: E402

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))


def test_shape_keeps_date_tokens_and_word_before_only():
    text = ("ACME Widgets Limited has informed the Exchange that a meeting of the Board of Directors will be held on "
            "15-Jan-2027 to consider the unaudited results for the quarter ended 31-Dec-2026.")
    s = fb.masked_shape(text, dt.date(2026, 12, 18))
    assert s["verdict"] == "PARSED" and s["kind"] == "RESULTS"
    assert [(t["before"], t["shape"], t["rule_reads"], t["tied"]) for t in s["tokens"]] == [
        ("on", "99-Aaa-9999", True, True), ("ended", "99-Aaa-9999", True, False)]
    out = json.dumps(s).lower()
    for word in ("acme", "widgets", "exchange", "directors", "consider", "unaudited", "jan", "2027"):
        assert word not in out, word


def test_shape_finds_date_like_tokens_the_rule_cannot_read():
    s = fb.masked_shape("Board meeting on 2027/01/15 and record date 15-01-27, meeting at 10.30 hrs")
    assert [(t["before"], t["shape"], t["rule_reads"]) for t in s["tokens"]] == [
        ("on", "9999/99/99", False), ("date", "99-99-99", False)]
    assert s["verdict"] == "NO_DATE_IN_TEXT"


def test_shape_word_before_is_letters_only_and_short():
    s = fb.masked_shape("15 January, 2027: meeting. Scheduled(on) January 16th, 2027")
    assert [t["before"] for t in s["tokens"]] == ["", "scheduledon"]
    assert s["tokens"][1]["shape"] == "Aaaaaaa 99aa, 9999"
    assert fb.masked_shape("")["verdict"] == "NO_DESCRIPTION" and fb.masked_shape("")["tokens"] == []


def _rss(descs):
    items = "".join(f"<item><title>Co {i} Limited</title><link>https://nsearchives.nseindia.com/x{i}.pdf</link>"
                    f"<pubDate>Fri, 18 Dec 2026 10:0{i}:00 +0530</pubDate><description>{d}</description></item>"
                    for i, d in enumerate(descs))
    return f"<?xml version='1.0'?><rss><channel>{items}</channel></rss>".encode()


class _Resp:
    def __init__(self, body):
        self.body = body

    def read(self):
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_shape_cli_prints_shapes_never_titles_or_links(capsys):
    body = _rss(["Board meeting to be held on 15-Jan-2027 to consider results", "Outcome dated 17-12-2026"])
    code = fb.main(["shape", "--now", "2026-12-18T12:00:00+05:30"], opener=lambda req, timeout=None: _Resp(body))
    out = capsys.readouterr().out
    assert code == 0
    assert "BOARD_MEETINGS_SHAPE | ok | 2 items" in out and "PARSED" in out and "DATE_NOT_TIED_TO_MEETING" in out
    for word in ("Co 0", "Limited", "x0.pdf", "consider", "Outcome"):
        assert word not in out, word


def test_shape_cli_fault_is_a_line_never_a_red_run(capsys):
    def boom(req, timeout=None):
        raise OSError("403 Forbidden")
    assert fb.main(["shape", "--now", "2026-12-18T12:00:00+05:30"], opener=boom, sleep=lambda s: None) == 0
    assert "BOARD_MEETINGS_SHAPE | FAILED" in capsys.readouterr().out


def test_probe_workflow_has_the_shape_step_and_no_forbidden_api():
    wf = (REPO / ".github" / "workflows" / "probe_sources.yml").read_text(encoding="utf-8")
    assert "reports/asm" not in wf                       # G022 is answered; its probe went on 24 Dec 2026 (G295)
    assert "engine/news/filings_build.py shape" in wf
    assert "https://www.nseindia.com/api" not in wf and "//www.nseindia.com/api" not in wf
