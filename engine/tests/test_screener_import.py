"""Step 2A: Screener export importer (D3). Offline; every export here is SYNTHETIC (made-up numbers),
built inside the test (the repo's .gitignore blocks committed .xlsx files on purpose)."""
import csv
import json
import sys
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import fundamentals  # noqa: E402
import screener_import as si  # noqa: E402

MAP = json.loads(si.MAP_FILE.read_text(encoding="utf-8"))
UNIVERSE = {
    "AAA": {"symbol": "AAA", "is_financial": "no", "financial_type": "none"},
    "BBB": {"symbol": "BBB", "is_financial": "no", "financial_type": "none"},
    "BNK": {"symbol": "BNK", "is_financial": "yes", "financial_type": "bank"},
    "NBF": {"symbol": "NBF", "is_financial": "yes", "financial_type": "nbfc"},
    "INS": {"symbol": "INS", "is_financial": "yes", "financial_type": "insurer"},
    "UNR": {"symbol": "UNR", "is_financial": "yes", "financial_type": ""},
}
HEADER = ["S.No.", "Name", "NSE Code", "CMP Rs.", "P/E", "ROCE %", "ROE %", "Debt / Eq", "Pledged %",
          "5Yrs PE", "CF Opr Last Yr Rs.Cr.", "Profit after tax last year", "ROA 12M %", "Gross NPA %",
          "Net NPA %", "CMP / BV"]
ROWS = [
    ["1", "Aaa Ltd", "AAA", "100", "20.5", "25.1", "18.2", "0.3", "0", "22", "120", "100", "", "", "", "4"],
    ["2", "Bbb Ltd", "BBB", "50", "", "12%", "9.5", "1.1", "2.5", "", "-10", "0", "", "", "", "1.2"],
    ["3", "Bnk Bank", "BNK", "800", "15", "", "16", "", "0", "", "", "", "1.4", "2.1", "0.6", "2.2"],
    ["4", "Nbf Fin", "NBF", "300", "25", "11", "14", "5", "0", "", "", "", "2.5", "3.0", "1.2", "3.1"],
    ["5", "Ins Life", "INS", "600", "60", "", "12", "", "0", "", "", "", "", "", "", "8"],
    ["6", "Unr Cap", "UNR", "60", "30", "", "20", "", "0", "", "", "", "", "", "", "5"],
    ["7", "Bse Only", "", "10", "5", "10", "10", "0", "0", "", "", "", "", "", "", "1"],
    ["8", "Zzz Ltd", "ZZZ", "10", "5", "10", "10", "0", "0", "", "", "", "", "", "", "1"],
]


def write_xlsx(path, rows, shared=True):
    """Minimal SYNTHETIC .xlsx (shared strings for text, numbers as values)."""
    strings, sheet_rows = [], []
    for r_i, row in enumerate(rows, start=1):
        cells = []
        for c_i, v in enumerate(row):
            ref = f"{chr(65 + c_i) if c_i < 26 else 'A' + chr(65 + c_i - 26)}{r_i}"
            if v == "":
                continue
            try:
                float(v)
                cells.append(f'<c r="{ref}"><v>{v}</v></c>')
            except ValueError:
                if shared:
                    strings.append(v)
                    cells.append(f'<c r="{ref}" t="s"><v>{len(strings) - 1}</v></c>')
                else:
                    cells.append(f'<c r="{ref}" t="inlineStr"><is><t>{escape(v)}</t></is></c>')
        sheet_rows.append(f'<row r="{r_i}">{"".join(cells)}</row>')
    m = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    r = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("xl/workbook.xml", f'<workbook xmlns="{m}" xmlns:r="{r}"><sheets>'
                                      f'<sheet name="Results" sheetId="1" r:id="rId1"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels",
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="x" Target="worksheets/sheet1.xml"/></Relationships>')
        z.writestr("xl/worksheets/sheet1.xml", f'<worksheet xmlns="{m}"><sheetData>{"".join(sheet_rows)}</sheetData></worksheet>')
        if shared:
            z.writestr("xl/sharedStrings.xml", f'<sst xmlns="{m}">' +
                       "".join(f"<si><t>{escape(s)}</t></si>" for s in strings) + "</sst>")


def write_csv(path, rows):
    with open(path, "w", encoding="utf-8", newline="") as fh:
        csv.writer(fh).writerows(rows)


@pytest.fixture(params=["xlsx_shared", "xlsx_inline", "csv"])
def export(tmp_path, request):
    rows = [["Screen results (SYNTHETIC)"], HEADER] + ROWS
    if request.param == "csv":
        p = tmp_path / "SYNTHETIC_screen.csv"
        write_csv(p, rows)
    else:
        p = tmp_path / "SYNTHETIC_screen.xlsx"
        write_xlsx(p, rows, shared=request.param == "xlsx_shared")
    return p


def test_import_routes_rows_and_reports_gaps(export, tmp_path):
    res = si.import_export(export, asof="2026-11-30", universe=UNIVERSE, mapping=MAP)
    rep = res["report"]
    nf = {r["symbol"]: r for r in res["rows"]["non_financial"]}
    fin = {r["symbol"]: r for r in res["rows"]["financial"]}
    assert set(nf) == {"AAA", "BBB"} and set(fin) == {"BNK", "NBF"}
    a = nf["AAA"]
    assert (a["roe_pct"], a["roce_pct"], a["debt_to_equity"], a["pe"], a["pe_5y_median"], a["ocf_to_pat"]) == \
        ("18.2", "25.1", "0.3", "20.5", "22", "1.2")
    assert nf["BBB"]["roce_pct"] == "12" and nf["BBB"]["ocf_to_pat"] == ""      # '%' stripped; PAT 0 -> no ratio
    assert "Screener.in screen export SYNTHETIC_screen" in a["source"] and a["asof"] == "2026-11-30"
    assert fin["BNK"]["crar_pct"] == "" and fin["BNK"]["gnpa_pct"] == "2.1"
    assert "crar_pct" in rep["missing_fields"]["financial"] and "pb_5y_median" in rep["missing_fields"]["financial"]
    assert rep["insufficient_data"]["BNK"] == ["crar_pct", "pb_5y_median"]
    assert rep["not_in_universe"] == ["ZZZ"]
    assert {x["symbol"] for x in rep["financial_not_lender"]} == {"INS", "UNR"}
    assert any(s["reason"].startswith("no NSE code") for s in rep["skipped_rows"])
    out = si.write_outputs(res, tmp_path / "out")
    assert out["rows_written"]["non_financial"]["accepted_by_fundamentals_py"] == 2
    assert out["rows_written"]["financial"]["accepted_by_fundamentals_py"] == 2
    loaded = fundamentals.load(tmp_path / "out" / "fundamentals_financials.csv")
    assert loaded["kind"] == "financial" and loaded["rows"]["NBF"]["roa_pct"] == 2.5
    assert (tmp_path / "out" / "screener_import_report.json").exists()


def test_fraction_column_rejected_whole(tmp_path):
    rows = [HEADER] + [[str(i), f"C{i}", f"S{i:02d}", "1", "10", "0.2", "0.15", "0.1", "0", "", "", "", "", "", "", "1"]
                       for i in range(12)]
    p = tmp_path / "f.csv"
    write_csv(p, rows)
    uni = {f"S{i:02d}": {"is_financial": "no", "financial_type": "none"} for i in range(12)}
    res = si.import_export(p, asof="2026-11-30", universe=uni, mapping=MAP)
    assert "roe_pct" in res["report"]["missing_fields"]["non_financial"]
    assert any("UNIT_SUSPECT_FRACTION" in u for u in res["report"]["unit_problems"])
    assert all(r["roe_pct"] == "" for r in res["rows"]["non_financial"])


def test_lakh_header_not_used_for_crore_ratio(tmp_path):
    h = [x if x != "CF Opr Last Yr Rs.Cr." else "Cash from operations last year" for x in HEADER]
    h = [x if x != "Profit after tax last year" else "Profit after tax last year" for x in h]
    m = json.loads(json.dumps(MAP))
    m["fields"]["non_financial"]["ocf_to_pat"]["denominator"]["aliases"] = ["PAT Rs. Lakh"]
    h[11] = "PAT Rs. Lakh"
    p = tmp_path / "l.csv"
    write_csv(p, [h] + ROWS)
    res = si.import_export(p, asof="2026-11-30", universe=UNIVERSE, mapping=m)
    assert "ocf_to_pat" in res["report"]["missing_fields"]["non_financial"]
    assert any("not both Rs crore" in u for u in res["report"]["unit_problems"])


def test_duplicate_symbol_rows_both_skipped(tmp_path):
    p = tmp_path / "d.csv"
    write_csv(p, [HEADER, ROWS[0], ROWS[0]])
    res = si.import_export(p, asof="2026-11-30", universe=UNIVERSE, mapping=MAP)
    assert res["rows"]["non_financial"] == [] and len(res["report"]["skipped_rows"]) == 2


@pytest.mark.parametrize("asof, msg", [("2026-13-01", "not YYYY-MM-DD"), ("2999-01-01", "future")])
def test_bad_asof_refused(export, asof, msg):
    with pytest.raises(si.ImportError_, match=msg):
        si.import_export(export, asof=asof, universe=UNIVERSE, mapping=MAP)


def test_no_nse_code_column_refused(tmp_path):
    p = tmp_path / "n.csv"
    write_csv(p, [[h for h in HEADER if h != "NSE Code"]])
    with pytest.raises(si.ImportError_, match="NSE Code"):
        si.import_export(p, asof="2026-11-30", universe=UNIVERSE, mapping=MAP)


def test_refuses_to_write_into_engine_inputs(export):
    res = si.import_export(export, asof="2026-11-30", universe=UNIVERSE, mapping=MAP)
    with pytest.raises(si.ImportError_, match="engine/inputs"):
        si.write_outputs(res, si.ENGINE / "inputs")


def test_not_an_xlsx_and_wrong_type(tmp_path):
    p = tmp_path / "x.xlsx"
    p.write_bytes(b"not a zip")
    with pytest.raises(si.ImportError_, match="not an .xlsx"):
        si.read_export(p)
    with pytest.raises(si.ImportError_, match="only .xlsx and .csv"):
        si.read_export(tmp_path / "x.pdf")


def test_cli_end_to_end(export, tmp_path, capsys):
    u = tmp_path / "u.csv"
    with open(u, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["symbol", "is_financial", "financial_type"])
        w.writeheader()
        w.writerows({"symbol": k, "is_financial": v["is_financial"], "financial_type": v["financial_type"]}
                    for k, v in UNIVERSE.items())
    rc = si.main(["--in", str(export), "--asof", "2026-11-30", "--out-dir", str(tmp_path / "o"), "--universe", str(u)])
    assert rc == 0 and "written non_financial: 2, financial: 2" in capsys.readouterr().out


def test_mapping_file_is_marked_verify_and_covers_every_field():
    assert MAP["status"].startswith("VERIFY")
    for kind in ("non_financial", "financial"):
        assert set(MAP["fields"][kind]) == set(fundamentals.KINDS[kind]["ranges"])
