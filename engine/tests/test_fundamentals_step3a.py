"""Step 3A: fundamentals source probe, readers, build CLI, coverage report and lender-type overrides.

Offline only. Fixtures: a trimmed copy of the public RBI SCB list page and the NSE MCP quote keys
recorded by the GitHub probe (2026-12-08); SYNTHETIC files are marked as such.
"""
import csv
import io
import json
import re
import sys
import zipfile
import datetime as dt
from pathlib import Path

import pytest

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))
import fundamentals as fm  # noqa: E402
import fundamentals_build as fb  # noqa: E402
import fundamentals_probe as fp  # noqa: E402
import fundamentals_readers as fr  # noqa: E402
from universe import classify  # noqa: E402

FIX = ENGINE / "tests" / "fixtures" / "fundamentals"
CFG = ENGINE / "config"
UNI = CFG / "universe"
TODAY = dt.date(2026, 12, 8)
SCB_BANKS = ["City Union Bank Ltd.", "IDBI Bank Ltd.", "Jammu & Kashmir Bank Ltd.", "Karur Vysya Bank Ltd."]


def make_xlsx(rows, shared=True) -> bytes:
    """Tiny SYNTHETIC .xlsx (shared strings for text, numbers inline) for the stdlib reader."""
    strings, idx = [], {}
    sheet_rows = []
    for i, row in enumerate(rows, start=1):
        cells = []
        for j, v in enumerate(row):
            ref = f"{chr(65 + j)}{i}"
            if isinstance(v, (int, float)):
                cells.append(f'<c r="{ref}"><v>{v}</v></c>')
            elif shared:
                if v not in idx:
                    idx[v] = len(strings)
                    strings.append(v)
                cells.append(f'<c r="{ref}" t="s"><v>{idx[v]}</v></c>')
            else:
                cells.append(f'<c r="{ref}" t="inlineStr"><is><t>{v}</t></is></c>')
        sheet_rows.append(f'<row r="{i}">{"".join(cells)}</row>')
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    rns = 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("xl/workbook.xml", f'<workbook {ns} {rns}><sheets><sheet name="List of NBFCs" sheetId="1" '
                                      f'r:id="rId1"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels",
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="worksheet" Target="worksheets/sheet1.xml"/></Relationships>')
        z.writestr("xl/worksheets/sheet1.xml", f'<worksheet {ns}><sheetData>{"".join(sheet_rows)}</sheetData></worksheet>')
        if shared:
            z.writestr("xl/sharedStrings.xml", f'<sst {ns}>' + "".join(f"<si><t>{s}</t></si>" for s in strings) + "</sst>")
    return buf.getvalue()


NBFC_ROWS = [  # SYNTHETIC layout like RBI's registry; the three company rows are as printed in the public list
    ["List of NBFCs registered with the RBI (as on September 30, 2026)"],
    ["Sl. No.", "NBFC Name", "Regional Office", "Classification", "Layer"],
    [1, "REC Limited", "New Delhi", "IFC", "Upper"],
    [2, "Creditaccess Grameen Limited", "Bengaluru", "MFI", "Middle"],
    [3, "JM Financial Products Limited", "Mumbai", "ICC", "Middle"],
]


# ---------------------------------------------------------------- readers
def test_norm_name_matches_rbi_and_niftyindices_spellings():
    assert fr.norm_name("Jammu & Kashmir Bank Ltd.") == fr.norm_name("Jammu &amp; Kashmir Bank Limited")
    assert fr.norm_name("Housing & Urban Development Corporation Ltd.") == \
        fr.norm_name("Housing and Urban Development Corporation Limited")
    assert fr.norm_name("REC Ltd.") == "rec"


def test_find_names_rows_need_an_exact_cell_not_a_substring():
    m = fr.find_names(NBFC_ROWS, ["REC Ltd.", "JM Financial Ltd.", "CreditAccess Grameen Ltd."])
    assert set(m) == {"REC Ltd.", "CreditAccess Grameen Ltd."}          # JM Financial Products is a subsidiary
    assert m["REC Ltd."][0][3] == "IFC"


def test_html_text_and_find_names_on_recorded_rbi_scb_page():
    body = (FIX / "rbi_scb_list_page_trimmed_2026-12-08.html").read_text(encoding="utf-8")
    m = fr.find_names(fr.html_text(body), SCB_BANKS + ["Bajaj Finserv Ltd.", "REC Ltd."])
    assert sorted(m) == sorted(SCB_BANKS)


def test_human_check_page_is_an_error_not_data():
    body = (FIX / "SYNTHETIC_human_check_page.html").read_text(encoding="utf-8")
    with pytest.raises(fr.ReadError):
        fr.html_text(body)
    with pytest.raises(fr.ReadError):
        fr.html_links(body, "https://example.invalid/")


def test_html_links_absolute_https_and_pattern():
    body = '<a href="/rdocs/a.XLSX">List</a><a href="b.pdf">B</a><a href="javascript:x()">J</a><a href="#top">T</a>'
    links = fr.html_links(body, "https://rbi.org.in/Scripts/x.aspx", r"(?i)\.xlsx$")
    assert links == [{"url": "https://rbi.org.in/rdocs/a.XLSX", "text": "List"}]


@pytest.mark.parametrize("shared", [True, False])
def test_xlsx_reader_stdlib(shared):
    sheets = fr.xlsx_sheets(make_xlsx(NBFC_ROWS, shared=shared))
    rows = sheets["List of NBFCs"]
    assert rows[1][1] == "NBFC Name" and rows[2] == ["1", "REC Limited", "New Delhi", "IFC", "Upper"]
    assert fr.header_row(rows, ("nbfc name", "classification")) == 1


def test_xlsx_reader_refuses_non_zip_and_pdf_magic():
    with pytest.raises(fr.ReadError):
        fr.xlsx_sheets(b"<html>not a spreadsheet</html>")
    assert fr.is_pdf(b"%PDF-1.7 ...") and not fr.is_pdf(b"<html>")


# ---------------------------------------------------------------- probe
def _fetch_map(mapping):
    def fetch(url, proto):
        code, data = mapping.get(url, ("000", b""))
        return {"http": code, "protocol": "1.1", "bytes": len(data), "content_type": "", "redirected_to": None,
                "elapsed_s": 0.0, "curl_exit": 0 if code != "000" else 28, "error": None, "data": data}
    return fetch


def _mcp_ok(ep, hint):
    keys = json.loads((FIX / "mcp_quote_keys_2026-12-08.json").read_text(encoding="utf-8"))
    k = next(v for n, v in keys.items() if n.startswith(ep["id"]))
    return {"id": ep["id"], "url": ep["url"], "http": "200", "tools": ["get_index_valuation", "get_bulk_quote"],
            "fundamental_like_tools": [], "ok": True, "error": None, "elapsed_s": 0.1,
            "calls": [{"tool": "x", "ok": True, "keys": k, "fundamental_like_keys": [x for x in k if hint.search(x)]}]}


def test_probe_table_from_recorded_replies():
    cfg = json.loads((CFG / "fundamentals_sources.json").read_text(encoding="utf-8"))
    scb = (FIX / "rbi_scb_list_page_trimmed_2026-12-08.html").read_bytes() + b"<p>" + b"x" * 600 + b"</p>"
    human = (FIX / "SYNTHETIC_human_check_page.html").read_bytes()
    url = {c["id"]: c["url"] for c in cfg["candidates"]}
    fetch = _fetch_map({url["rbi_scb_list_page"]: ("200", scb), url["rbi_nbfc_list_xlsx"]: ("200", human),
                        url["rbi_scb_list_pdf"]: ("200", human), url["mca_portal"]: ("403", b"denied"),
                        url["rbi_strbi_page"]: ("200", b'<a href="/x/Utkarsh.pdf">RBI Vision and Values</a>')})
    run, samples = fp.run_probe(cfg, SCB_BANKS + ["REC Ltd."], fetch=fetch, mcp=_mcp_ok)
    rows = {(r["source"], r["requested"]): r for r in run["rows"]}
    assert rows[("rbi_scb_list_page", "http1.1")]["parse_ok"] is True
    assert sorted(rows[("rbi_scb_list_page", "http1.1")]["matches"]) == sorted(SCB_BANKS)
    assert rows[("rbi_scb_list_page", "http1.1")]["fields"] == ["financial_type=bank"]
    assert "human-check" in rows[("rbi_nbfc_list_xlsx", "http1.1")]["parse_error"]
    assert rows[("rbi_strbi_page", "http1.1")]["parse_ok"] is False           # generic links are not tables
    assert rows[("nse_archives_host", "http2")]["parse_error"] == "no 2xx reply"
    assert all("data" not in r for r in run["rows"])                          # raw bytes never logged
    assert "rbi_scb_list_page" in samples
    # recorded MCP quote keys carry no fundamentals field (the "type" key is not mistaken for PE)
    assert all(c["fundamental_like_keys"] == [] for m in run["mcp"] for c in m["calls"])
    table = fp.summarise({"runs": [run, run]})
    assert "rbi_scb_list_page      http1.1 2/2" in table and "nse_archives_host      http1.1 0/2" in table


def test_probe_lender_names_include_overrides():
    names = fp.lender_names()
    assert len(names) == 23 and "Power Finance Corporation Ltd." in names


def test_sources_config_has_no_forbidden_source():
    cfg = json.loads((CFG / "fundamentals_sources.json").read_text(encoding="utf-8"))
    bad = re.compile(r"(?i)bseindia|screener|tickertape|moneycontrol|yahoo|nseindia\.com/api")
    for c in cfg["candidates"] + cfg["mcp_endpoints"]:
        assert c["url"].startswith("https://") and not bad.search(c["url"])
    for g in cfg["field_groups"].values():
        assert set(g["working_sources"]) <= {c["id"] for c in cfg["candidates"]}


# ---------------------------------------------------------------- build
def test_unit_helpers():
    assert fb.to_pct(0.125, "fraction") == pytest.approx(12.5) and fb.to_pct(12.5, "pct") == 12.5
    with pytest.raises(fb.UnitError):
        fb.to_pct(12.5, "fraction")                  # a percent mislabelled as a fraction
    with pytest.raises(fb.UnitError):
        fb.to_pct(1, "bps")
    assert fb.to_crore(250, "lakh") == pytest.approx(2.5) and fb.to_crore(1e7, "rupees") == pytest.approx(1)
    with pytest.raises(fb.UnitError):
        fb.to_crore(1, "lacs")
    assert fb.ratio(120, 100) == 1.2 and fb.ratio(5, -10) is None and fb.ratio(5, 0) is None
    assert fb.ratio(None, 10) is None


def _build(tmp_path, readers=None, config=None, **kw):
    cfgp = CFG / "fundamentals_sources.json"
    if config is not None:
        cfgp = tmp_path / "cfg.json"
        cfgp.write_text(json.dumps(config))
    out = []
    rc = fb.build(universe_path=UNI / "nifty500.csv", config_path=cfgp, out_dir=tmp_path,
                  coverage_path=tmp_path / "cov.json", asof="2026-12-08", readers=readers or {},
                  today=TODAY, out=out.append, **kw)
    return rc, out


def test_build_without_working_source_writes_header_only_and_honest_coverage(tmp_path):
    rc, out = _build(tmp_path)
    assert rc == 0 and out[-1].startswith("RESULT WRITTEN")
    assert (tmp_path / "fundamentals.csv").read_text() == ",".join(fm.columns("non_financial")) + "\n"
    assert (tmp_path / "fundamentals_financials.csv").read_text() == ",".join(fm.columns("financial")) + "\n"
    cov = json.loads((tmp_path / "cov.json").read_text())
    assert cov["eligible_symbols"] == 450
    assert cov["eligible_non_financial"] + cov["eligible_financial"] == 450
    assert "unresolved" not in cov["eligible_financial_by_type"]
    for f in cov["files"].values():
        for c in f["fields"].values():
            assert c["filled"] == 0 and c["missing"] == c["eligible"] and c["why_missing"]
    assert cov["symbols_with_enough_quality_inputs"] == 0


def test_committed_coverage_matches_a_fresh_build(tmp_path):
    _build(tmp_path)
    fresh = json.loads((tmp_path / "cov.json").read_text())
    committed = json.loads((CFG / "fundamentals_coverage.json").read_text(encoding="utf-8"))
    assert fresh == committed


def test_committed_input_files_equal_build_output(tmp_path):
    _build(tmp_path)
    for name in ("fundamentals.csv", "fundamentals_financials.csv"):
        assert (tmp_path / name).read_text() == (ENGINE / "inputs" / name).read_text(encoding="utf-8")


def _cfg_with_reader(group="bank_ratios"):
    cfg = json.loads((CFG / "fundamentals_sources.json").read_text(encoding="utf-8"))
    cfg["field_groups"][group]["working_sources"] = ["rbi_scb_list_page"]   # any candidate id, SYNTHETIC reader
    return cfg


def test_build_with_a_reader_writes_valid_rows_one_source_per_row(tmp_path):
    def reader(universe, asof):  # SYNTHETIC numbers
        return {"CUB": {"values": {"roa_pct": 1.5, "gnpa_pct": 3.0, "nnpa_pct": 1.2, "crar_pct": 22.0,
                                   "roce_pct": 99.0},                         # roce is not a lender field
                        "source": "https://example.org/SYNTHETIC", "asof": "2026-03-31"},
                "RELIANCE": {"values": {"roa_pct": 5.0}, "source": "https://example.org/SYNTHETIC",
                             "asof": "2026-03-31"},                           # not a lender: ignored
                "NOTINUNIVERSE": {"values": {"roa_pct": 1.0}, "source": "https://example.org/S", "asof": "2026-03-31"}}
    rc, out = _build(tmp_path, readers={"rbi_scb_list_page": reader}, config=_cfg_with_reader())
    assert rc == 0
    rows = list(csv.DictReader(open(tmp_path / "fundamentals_financials.csv")))
    assert [r["symbol"] for r in rows] == ["CUB"] and rows[0]["roa_pct"] == "1.5" and rows[0]["roe_pct"] == ""
    assert (tmp_path / "fundamentals.csv").read_text().count("\n") == 1
    loaded = fm.load(tmp_path / "fundamentals_financials.csv", today=TODAY)
    assert loaded["problems"] == [] and loaded["rows"]["CUB"]["crar_pct"] == 22.0
    cov = json.loads((tmp_path / "cov.json").read_text())
    assert cov["files"]["fundamentals_financials.csv"]["fields"]["roa_pct"]["filled"] == 1


def test_build_refuses_to_write_when_a_value_fails_sanity_ranges(tmp_path):
    def reader(universe, asof):  # SYNTHETIC: net NPA above gross NPA is impossible (D16)
        return {"CUB": {"values": {"gnpa_pct": 1.0, "nnpa_pct": 3.0}, "source": "https://example.org/S",
                        "asof": "2026-03-31"}}
    rc, out = _build(tmp_path, readers={"rbi_scb_list_page": reader}, config=_cfg_with_reader())
    assert rc == 1 and out[-1].startswith("RESULT NOT WRITTEN")
    assert not (tmp_path / "fundamentals_financials.csv").exists()


def test_build_reports_a_failing_reader_and_continues(tmp_path):
    def reader(universe, asof):
        raise TimeoutError("SYNTHETIC")
    rc, out = _build(tmp_path, readers={"rbi_scb_list_page": reader}, config=_cfg_with_reader(), dry_run=True)
    assert rc == 0 and out[-1] == "RESULT DRY RUN (nothing written)"
    assert not (tmp_path / "cov.json").exists()


# ---------------------------------------------------------------- lender types
def test_all_23_lender_types_resolved_with_sourced_reviewed_rows():
    cov = json.loads((UNI / "classification_coverage.json").read_text(encoding="utf-8"))
    assert cov["financial"]["type_unresolved"] == 0 and cov["gaps"]["financial_type"] == []
    assert cov["override_problems"] == []
    universe = {r["symbol"]: r for r in classify.read_universe(UNI / "nifty500.csv")}
    with open(UNI / "classification_overrides.csv", encoding="utf-8", newline="") as fh:
        ov = list(csv.DictReader(fh))
    assert len(ov) == 23
    evidence = {e["symbol"]: e for e in json.loads((CFG / "fundamentals_sources.json").read_text(
        encoding="utf-8"))["lender_type_evidence"]}
    for r in ov:
        assert fm.check_source(r["source"]) is None and r["reviewed_by"] and r["reviewed_on"] == "2026-12-08"
        assert universe[r["symbol"]]["financial_type"] == r["financial_type"]
        assert universe[r["symbol"]]["is_financial"] == "yes"
        assert evidence[r["symbol"]]["financial_type"] == r["financial_type"]
        if r["financial_type"] == "bank":
            assert r["source"] == "https://www.rbi.org.in/Scripts/bs_viewcontent.aspx?Id=3657"
        elif r["financial_type"] == "nbfc":
            assert r["source"].endswith("List_of_NBFCs_and_ARCs_registered_with_the_RBI.XLSX")
            assert evidence[r["symbol"]]["rbi_classification"] in ("ICC", "ICC*", "IFC", "MFI", "CIC")
