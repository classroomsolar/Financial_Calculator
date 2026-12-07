"""Step 2B: the reader run end to end on SYNTHETIC papers (offline, no secrets).

Covers: dry run output is schema-valid; missing paper is a status; secrets-missing path exits 0;
PDFs are deleted in `finally` even when the run fails; no paper today; number parsing; D20 hard events.
"""
import datetime as dt
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from news import drive, facts, netio, run_reader, synthetic, validate  # noqa: E402
from news.resolver import Resolver  # noqa: E402

ENGINE = Path(__file__).resolve().parents[1]
CFG = run_reader.load_config(ENGINE / "config" / "news_reader.json")
DAY = dt.date(2026, 12, 7)
NOW = dt.datetime(2026, 12, 7, 7, 35, tzinfo=run_reader.IST)


def dry(tmp_path, **kw):
    args = dict(drive_api=synthetic.SyntheticDrive(DAY), ai_call=synthetic.SyntheticAI(),
                resolver=Resolver(synthetic.SYNTHETIC_MASTER, []), tmp_root=str(tmp_path / "tmp"))
    args.update(kw)
    (tmp_path / "tmp").mkdir(exist_ok=True)
    return run_reader.run(DAY, tmp_path / "out", CFG, mode="dry_run", env={}, now=NOW, **args)


def test_dry_run_end_to_end(tmp_path):
    code, rep = dry(tmp_path)
    assert code == 0 and rep["status"] == "PARTIAL"
    st = {p["paper"]: p["status"] for p in rep["papers"]}
    assert st == {"FE": "READ", "ET": "READ", "MINT": "MISSING", "BS": "READ"}
    doc = json.loads((tmp_path / "out" / "facts_2026-12-07.json").read_text())
    assert validate.validate_def(doc, "facts_file") == []
    assert doc["synthetic"] is True and doc["mode"] == "dry_run"
    assert rep["pdfs_downloaded"] == 3 and rep["pdfs_deleted"] is True and rep["temp_dir_removed"] is True
    assert not list((tmp_path / "tmp").glob("**/*.pdf")) and not list((tmp_path / "out").glob("*.pdf"))
    assert any("NOT_A_CATEGORY" in d for d in rep["items_dropped"])
    assert rep["copy_check"]["counts"]["REMOVED_COPY_RUN"] == 1 and rep["copy_check"]["counts"]["TRIMMED"] == 1
    flag = doc["items"]["red_flags"][0]
    assert flag["derived"]["hard_event"] is True and flag["source"] == {"paper": "ET", "date": "2026-12-07", "page": 1}
    for k, items in doc["items"].items():
        for it in items:
            s = it["fact"].get("summary")
            assert s is None or len(s.split()) <= 40


def test_every_item_is_source_tagged(tmp_path):
    dry(tmp_path)
    doc = json.loads((tmp_path / "out" / "facts_2026-12-07.json").read_text())
    ids = [it["id"] for v in doc["items"].values() for it in v]
    assert len(ids) == len(set(ids))
    assert all(it["source"]["paper"] in ("FE", "ET", "BS") for v in doc["items"].values() for it in v)


def test_secrets_missing_exits_zero_with_status(tmp_path):
    code, rep = run_reader.run(DAY, tmp_path, CFG, mode="real", env={}, now=NOW)
    assert code == 0 and rep["status"] == "SECRETS_MISSING"
    assert rep["secrets_present"] == {"ANTHROPIC_API_KEY": False, "GOOGLE_SERVICE_ACCOUNT_JSON": False}
    assert "ANTHROPIC_API_KEY" in rep["errors"][0] and "GOOGLE_SERVICE_ACCOUNT_JSON" in rep["errors"][0]
    doc = json.loads((tmp_path / "facts_2026-12-07.json").read_text())
    assert doc["status"] == "SECRETS_MISSING" and validate.validate_def(doc, "facts_file") == []
    assert all(p["status"] == "NOT_RUN" for p in doc["papers"])
    assert rep["pdfs_deleted"] is True and rep["pdfs_downloaded"] == 0


def test_one_secret_missing_is_still_secrets_missing(tmp_path):
    code, rep = run_reader.run(DAY, tmp_path, CFG, mode="real", env={"ANTHROPIC_API_KEY": "x"}, now=NOW)
    assert code == 0 and rep["status"] == "SECRETS_MISSING" and rep["secrets_present"]["ANTHROPIC_API_KEY"] is True


def test_garbage_drive_secret_fails_closed_without_echo(tmp_path):
    env = {"ANTHROPIC_API_KEY": "x", "GOOGLE_SERVICE_ACCOUNT_JSON": "garbage-value-123"}
    code, rep = run_reader.run(DAY, tmp_path, CFG, mode="real", env=env, now=NOW)
    assert code == 1 and rep["status"] == "FAILED"
    text = (tmp_path / "run_report_2026-12-07.json").read_text()
    assert "GOOGLE_SERVICE_ACCOUNT_JSON" in text and "garbage-value-123" not in text
    assert not (tmp_path / "facts_2026-12-07.json").exists()


def test_pdfs_deleted_in_finally_when_the_api_refuses_the_key(tmp_path):
    def refused(req):
        raise netio.HttpError("api.anthropic.com/v1/messages: HTTP 401 authentication_error", 401)
    sd = synthetic.SyntheticDrive(DAY)
    code, rep = dry(tmp_path, drive_api=sd, ai_call=refused)
    assert code == 1 and rep["status"] == "FAILED" and rep["pdfs_deleted"] is True
    assert sd.downloaded and not any(p.exists() for p in sd.downloaded)
    assert not list((tmp_path / "tmp").glob("**/*.pdf"))


def test_pdfs_deleted_even_on_an_unexpected_crash(tmp_path):
    def boom(req):
        raise RuntimeError("unexpected")
    sd = synthetic.SyntheticDrive(DAY)
    with pytest.raises(RuntimeError):
        dry(tmp_path, drive_api=sd, ai_call=boom)
    assert sd.downloaded and not any(p.exists() for p in sd.downloaded)


def test_no_paper_today(tmp_path):
    sd = synthetic.SyntheticDrive(DAY + dt.timedelta(days=30))     # every file is from another day
    code, rep = dry(tmp_path, drive_api=sd)
    assert code == 0 and rep["status"] == "NO_PAPERS" and rep["pdfs_downloaded"] == 0


def test_every_paper_failing_fails_closed(tmp_path):
    def broken(req):
        raise netio.HttpError("api: failed after 5 attempts (HTTP 529)")
    code, rep = dry(tmp_path, ai_call=broken)
    assert code == 1 and rep["status"] == "FAILED" and rep["pdfs_deleted"] is True


def test_drive_failure_fails_closed(tmp_path):
    class Down:
        def list_files(self):
            raise drive.DriveError("Drive list failed: HTTP 403")
    code, rep = dry(tmp_path, drive_api=Down())
    assert code == 1 and "Drive list failed" in rep["errors"][-1]


def test_main_dry_run_cli(tmp_path, capsys):
    assert run_reader.main(["--dry-run", "--date", "2026-12-07", "--out", str(tmp_path)]) == 0
    out = capsys.readouterr().out.strip().splitlines()
    assert out[-1].startswith("news_reader STATUS=PARTIAL exit=0")
    assert (tmp_path / "facts_2026-12-07.json").exists() and (tmp_path / "run_report_2026-12-07.json").exists()


def test_bad_config_fails(tmp_path, capsys):
    p = tmp_path / "c.json"
    p.write_text("{}")
    assert run_reader.main(["--dry-run", "--config", str(p)]) == 1


# ---------------------------------------------------------------- derived fields
@pytest.mark.parametrize("text,parse,value,low,high", [
    ("Rs 1,250", "SINGLE", 1250.0, None, None), ("₹2,450", "SINGLE", 2450.0, None, None),
    ("1,240-1,260", "RANGE", None, 1240.0, 1260.0), ("Rs 1,240 to Rs 1,260", "RANGE", None, 1240.0, 1260.0),
    ("-0.4%", "SINGLE", -0.4, None, None), ("6.5%", "SINGLE", 6.5, None, None),
    ("3.2 lakh crore", "SINGLE", 3.2, None, None), ("Q2FY26", "UNPARSED", None, None, None),
    ("not given", "UNPARSED", None, None, None),
])
def test_parse_number_keeps_printed_value(text, parse, value, low, high):
    got = facts.parse_number(text)
    assert (got["text"], got["parse"], got["value"], got["low"], got["high"]) == (text, parse, value, low, high)
    assert facts.parse_number(None) is None


@pytest.mark.parametrize("flag,hard", [
    ({"type": "auditor_resignation"}, True), ({"type": "insolvency_or_nclt"}, True),
    ({"type": "sebi_or_regulator_order"}, True),
    ({"type": "debt_default_or_downgrade", "below_investment_grade_or_default": True}, True),
    ({"type": "debt_default_or_downgrade", "below_investment_grade_or_default": None}, False),
    ({"type": "fraud_or_forensic", "alleged_by_regulator": True}, True),
    ({"type": "fraud_or_forensic", "alleged_by_regulator": False}, False),
    ({"type": "pledge_increase"}, False), ({"type": "other"}, False),
])
def test_hard_event_rule_d20(flag, hard):
    assert facts.hard_event(flag) is hard
