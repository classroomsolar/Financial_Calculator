"""Step 2B: SYNTHETIC dry run end to end, the shared Step 2 contract (C1 paper codes, C2 statuses,
C4 field paths read by the 2D adapter) and the no-paid-API rule (offline)."""
import datetime as dt
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from news import output, papers, session_mode, validate  # noqa: E402

ENGINE = Path(__file__).resolve().parents[1]
REPO = ENGINE.parent
CFG = output.load_config(ENGINE / "config" / "news_reader.json")
DATE = "2026-12-07"
NOW = dt.datetime(2026, 12, 7, 7, 20, tzinfo=papers.IST)
CODES = ["FE", "ET", "Mint", "BS"]


@pytest.fixture
def dry(tmp_path):
    code, rep = session_mode.dry_run(DATE, tmp_path / "out", CFG, now=NOW, tmp_root=str(tmp_path))
    doc = json.loads((tmp_path / "out" / f"facts_{DATE}.json").read_text())
    return code, rep, doc, tmp_path


def test_dry_run_end_to_end(dry):
    code, rep, doc, tmp_path = dry
    assert code == 0 and rep["status"] == "PARTIAL" and rep["mode"] == "dry_run"
    assert {p["paper"]: p["status"] for p in rep["papers"]} == {"FE": "READ", "ET": "READ", "Mint": "PARTIAL",
                                                                "BS": "READ"}
    assert validate.validate_def(doc, "facts_file") == []
    assert doc["synthetic"] is True and doc["mode"] == "dry_run"
    assert rep["pdfs_deleted"] is True and rep["temp_dir_removed"] is True
    assert not list(tmp_path.glob("**/*.pdf")) and not list(tmp_path.glob("**/*.pdf.txt"))
    mint = next(p for p in rep["papers"] if p["paper"] == "Mint")                   # SYNTHETIC text-route file
    assert mint["note"].startswith("text route (Drive file over 10 MB)") and mint["pages_read"] == 3
    assert any(it["source"] == {"paper": "Mint", "date": DATE, "page": 1, "unit": "text_section", "printed_page": None}
               for it in doc["items"]["company_news"])
    assert rep["copy_check"]["counts"]["REMOVED_COPY_RUN"] == 1 and rep["copy_check"]["counts"]["TRIMMED"] == 1
    reasons = " | ".join(i["reason"] for i in rep["ignored_files"])
    assert "exact duplicate of FE_07122026.pdf" in reasons and "not today" in reasons
    bs = next(p for p in rep["papers"] if p["paper"] == "BS")
    assert "'Business Standard part 1.pdf' p.1-1" in bs["note"] and "'Business Standard part 2.pdf' p.2-2" in bs["note"]
    for items in doc["items"].values():
        for it in items:
            s = it["fact"].get("summary")
            assert s is None or len(s.split()) <= 40
    ids = [it["id"] for v in doc["items"].values() for it in v]
    assert len(ids) == len(set(ids))


def test_dry_run_cli(tmp_path, capsys):
    assert session_mode.main(["dry-run", "--date", DATE, "--out", str(tmp_path)]) == 0
    out = capsys.readouterr().out.strip().splitlines()
    assert out[-1].startswith("news_reader STATUS=PARTIAL exit=0")
    assert (tmp_path / f"facts_{DATE}.json").exists() and (tmp_path / f"run_report_{DATE}.json").exists()


def test_bad_config_fails(tmp_path, capsys):
    p = tmp_path / "c.json"
    p.write_text("{}")
    assert session_mode.main(["--config", str(p), "dry-run"]) == 1
    bad = dict(CFG, mode="api")
    p.write_text(json.dumps(bad))
    with pytest.raises(ValueError, match="claude_session"):
        output.load_config(p)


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
    assert {k: v["name"] for k, v in CFG["papers"].items()} == papers.DISPLAY == {
        "FE": "Financial Express", "ET": "Economic Times", "Mint": "Mint", "BS": "Business Standard"}


def test_paper_status_enum_is_the_c2_list():
    raw = json.loads(validate.SCHEMA_PATH.read_text())
    st = raw["$defs"]["paper_status"]["properties"]
    assert st["status"]["enum"] == ["READ", "PARTIAL", "MISSING", "AMBIGUOUS", "FAILED", "NOT_RUN"]
    assert "null" in st["pages_total"]["type"]


def test_modes_and_statuses_have_no_api_leftovers():
    raw = json.loads(validate.SCHEMA_PATH.read_text())
    ff = raw["$defs"]["facts_file"]["properties"]
    # gemini_script (GR-2, D95/D100): files converted by engine/news/gemini_import.py from Sir's Apps Script reader;
    # still no AI key or API call in this repo
    assert ff["mode"]["enum"] == ["claude_session", "dry_run", "gemini_script"]
    assert ff["status"]["enum"] == ["OK", "PARTIAL", "NO_PAPERS"]


# ---------------------------------------------------------------- C4: field paths the 2D adapter reads
def _get(d, path):
    for k in path.split("."):
        d = d[k]
    return d


def test_red_flag_item_has_the_c4_field_paths(dry):
    _, _, doc, _ = dry
    flag = doc["items"]["red_flags"][0]
    for path in ("source.paper", "source.date", "source.page", "fact.company_text", "fact.type", "fact.summary",
                 "derived.resolution.nse_symbol", "derived.hard_event", "id"):
        _get(flag, path)                                              # KeyError = contract broken
    assert doc["schema_version"] == "news-facts-1.1" and doc["kind"] == "newspaper_facts"
    assert _get(flag, "source.paper") in CODES and _get(flag, "source.date") == DATE
    assert isinstance(_get(flag, "source.page"), int) and isinstance(_get(flag, "derived.hard_event"), bool)
    assert _get(flag, "fact.type") == "auditor_resignation" and _get(flag, "derived.resolution.nse_symbol") == "SYNGAMMA"
    assert re.fullmatch(r"(FE|ET|Mint|BS)-p\d+-flag-\d+", flag["id"])
    req = json.loads(validate.SCHEMA_PATH.read_text())["$defs"]
    assert {"id", "source", "fact", "derived"} <= set(req["fact_red_flags"]["required"])
    assert {"paper", "date", "page"} <= set(req["source"]["required"])
    assert {"company_text", "type", "summary"} <= set(req["ai_red_flag"]["required"])


# ---------------------------------------------------------------- no paid API, no service account (Sir, 8 Dec 2026)
def test_no_api_key_service_account_or_model_name_in_the_reader():
    files = subprocess.run(["git", "ls-files", "engine/news", "engine/config/news_reader.json",
                            ".github/workflows/news_reader.yml", "engine/tests/test_news_*"],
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
    for gone in ("drive.py", "netio.py", "reader.py", "run_reader.py"):
        assert not (ENGINE / "news" / gone).exists()
