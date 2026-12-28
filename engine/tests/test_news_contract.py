"""The shared contract of the newspaper facts (C1 paper codes, C2 statuses), the engine's re-resolve of old facts and
the no-paid-API rule (offline)."""
import datetime as dt
import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from news import output, papers, validate  # noqa: E402

ENGINE = Path(__file__).resolve().parents[1]
REPO = ENGINE.parent
CFG = output.load_config(ENGINE / "config" / "news_reader.json")
DATE = "2026-12-07"
NOW = dt.datetime(2026, 12, 7, 7, 20, tzinfo=papers.IST)
CODES = ["FE", "ET", "Mint", "BS"]


# ---------------------------------------------------------------- C1 / C2
def _walk(node, path="#"):
    if isinstance(node, dict):
        yield path, node
        for k, v in node.items():
            yield from _walk(v, f"{path}/{k}")
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from _walk(v, f"{path}/{i}")


def test_paper_enum_is_exactly_fe_et_mint_bs_everywhere_in_schema():
    raw = json.loads(validate.SCHEMA_PATH.read_text())
    text = validate.SCHEMA_PATH.read_text()
    assert "MINT" not in text
    enums = [(p, n["enum"]) for p, n in _walk(raw) if isinstance(n.get("enum"), list)
             and set(n["enum"]) & {"FE", "ET", "BS", "Mint", "MINT"}]
    assert len(enums) >= 1                                            # paper_status.paper (the four papers)
    for p, e in enums:
        assert e == CODES, p
    # W6 (news-facts-1.1): item ids and source.paper also accept the extra-source codes MAG1..MAG9, never MINT
    patterns = [(p, n["pattern"]) for p, n in _walk(raw) if isinstance(n.get("pattern"), str) and "FE" in n["pattern"]]
    assert len(patterns) == 7                                         # 6 fact-id patterns + source.paper
    for p, pat in patterns:
        assert pat.startswith("^(FE|ET|Mint|BS|MAG[1-9])"), p
    assert list(raw["$defs"]["session_input"]["properties"]["papers"]["properties"]) == CODES + [
        f"MAG{i}" for i in range(1, 10)]
    assert raw["$defs"]["extra_source_status"]["properties"]["paper"]["pattern"] == "^MAG[1-9]$"
    assert papers.PAPERS == CODES and list(CFG["papers"]) == CODES
    assert {k: v["name"] for k, v in CFG["papers"].items()} == {
        "FE": "Financial Express", "ET": "Economic Times", "Mint": "Mint", "BS": "Business Standard"}


def test_paper_status_enum_is_the_c2_list():
    raw = json.loads(validate.SCHEMA_PATH.read_text())
    st = raw["$defs"]["paper_status"]["properties"]
    assert st["status"]["enum"] == ["READ", "PARTIAL", "MISSING", "AMBIGUOUS", "FAILED", "NOT_RUN"]
    assert "null" in st["pages_total"]["type"]


def test_modes_and_statuses_have_no_api_leftovers():
    raw = json.loads(validate.SCHEMA_PATH.read_text())
    ff = raw["$defs"]["facts_file"]["properties"]
    # gemini_script (GR-2, D95/D100): files converted by engine/news/gemini_import.py from Jay's Apps Script reader;
    # still no AI key or API call in this repo
    assert ff["mode"]["enum"] == ["claude_session", "dry_run", "gemini_script"]
    assert ff["status"]["enum"] == ["OK", "PARTIAL", "NO_PAPERS"]


@pytest.mark.parametrize("mode", ["claude_session", "gemini_script"])
def test_the_engine_upgrade_works_in_both_modes(monkeypatch, tmp_path, mode):
    from decision import newsfeed
    p = tmp_path / "news_reader.json"
    p.write_text(json.dumps({**CFG, "mode": mode}), encoding="utf-8")
    monkeypatch.setattr(newsfeed, "_UPGRADE", {})
    monkeypatch.setattr(output, "load_config", lambda _p, real=output.load_config: real(p))
    doc = {"items": {"red_flags": [{"fact": {"company_text": "SBI", "ticker_text": None},
                                    "derived": {"resolution": {"nse_symbol": None}}}]}}
    assert newsfeed.upgrade_doc(doc)["resolved"] == 1 and "error" not in doc["_engine_upgrade"]


# ---------------------------------------------------------------- no paid API, no service account (Jay, 8 Dec 2026)
def test_no_api_key_service_account_or_model_name_in_the_reader():
    files = subprocess.run(["git", "ls-files", "engine/news", "engine/config/news_reader.json",
                            "engine/tests/test_news_*"],
                           cwd=REPO, capture_output=True, text=True).stdout.split()
    assert files
    me = Path(__file__).name
    needles = ["GOOGLE_SERVICE_ACCOUNT_JSON", "ANTHROPIC_API_KEY", "service_account", "api.anthropic.com",
               "googleapis.com", "${{ secrets"]
    for f in files:
        if f.endswith(me) or not (REPO / f).is_file():
            continue
        text = (REPO / f).read_text(encoding="utf-8", errors="ignore")
        for n in needles:
            assert n not in text, f"{n} in {f}"
    cfg_text = (ENGINE / "config" / "news_reader.json").read_text()
    assert '"ai"' not in cfg_text and '"drive":' not in cfg_text and "model" not in cfg_text
    for gone in ("drive.py", "netio.py", "reader.py", "run_reader.py", "session_mode.py", "synthetic.py"):
        assert not (ENGINE / "news" / gone).exists()
