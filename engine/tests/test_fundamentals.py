"""WP 1.7: fundamentals file loading, validation and the `check` CLI. SYNTHETIC rows only (tmp files)."""
import datetime as dt
import sys
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))
import fundamentals as fm  # noqa: E402

TODAY = dt.date(2026, 12, 7)
NF_HEAD = "symbol,roe_pct,roce_pct,ocf_to_pat,debt_to_equity,promoter_pledge_pct,pe,pe_5y_median,source,asof\n"
FIN_HEAD = "symbol,roa_pct,roe_pct,gnpa_pct,nnpa_pct,crar_pct,promoter_pledge_pct,pb,pb_5y_median,source,asof\n"
GOOD = "SYNTH_A,22,24,1.1,0.1,0,20,26,Annual Report FY2025-26 p.12 (SYNTHETIC),2026-06-30\n"


def write(tmp_path, text, name="f.csv"):
    p = tmp_path / name
    p.write_text(text)
    return p


def test_good_row_loaded_with_values_and_kind(tmp_path):
    r = fm.load(write(tmp_path, NF_HEAD + GOOD), today=TODAY)
    assert r["kind"] == "non_financial" and r["problems"] == [] and r["file_error"] is None
    row = r["rows"]["SYNTH_A"]
    assert row["roe_pct"] == 22.0 and row["pe"] == 20.0 and row["stale"] is False and row["flags"] == []
    assert fm.status_entry(r, [{"symbol": "SYNTH_A", "is_financial": False}])["status"] == "ok"


def test_header_only_is_disabled_not_ok(tmp_path):
    r = fm.load(write(tmp_path, NF_HEAD), today=TODAY)
    st = fm.status_entry(r, [{"symbol": "SYNTH_A", "is_financial": False}, {"symbol": "SYNTH_B", "is_financial": True}])
    assert st["status"] == "disabled" and "no sourced rows yet" in st["error"]
    assert st["rows"] == 0 and st["symbols_missing"] == ["SYNTH_A"]       # only its own peer group


def test_real_input_files_are_header_only():
    for kind, spec in fm.KINDS.items():
        r = fm.load(spec["default_path"], today=TODAY)
        assert r["kind"] == kind and r["data_rows"] == 0 and r["problems"] == [] and r["file_error"] is None
        assert fm.status_entry(r)["status"] == "disabled"


def test_duplicate_symbol_rejects_both_rows(tmp_path):
    r = fm.load(write(tmp_path, NF_HEAD + GOOD + GOOD.replace(",22,", ",23,")), today=TODAY)
    assert r["rows"] == {} and "duplicate symbol" in r["problems"][0]
    assert fm.status_entry(r)["status"] == "failed"


def test_source_rules(tmp_path):
    rows = ["SYNTH_A,22,24,1.1,0.1,0,20,26,,2026-06-30\n",
            "SYNTH_B,22,24,1.1,0.1,0,20,26,http://example.invalid/ar.pdf,2026-06-30\n",
            "SYNTH_C,22,24,1.1,0.1,0,20,26,TBD,2026-06-30\n",
            "SYNTH_D,22,24,1.1,0.1,0,20,26,https://example.invalid/annual-report.pdf,2026-06-30\n"]
    r = fm.load(write(tmp_path, NF_HEAD + "".join(rows)), today=TODAY)
    assert set(r["rows"]) == {"SYNTH_D"}
    text = " | ".join(r["problems"])
    assert "no source/asof" in text and "https://" in text and "placeholder" in text
    assert fm.check_source("Annual Report FY2025-26 p.123") is None


def test_asof_rules_future_bad_format_and_stale(tmp_path):
    rows = ["SYNTH_A,22,24,1.1,0.1,0,20,26,Doc ref,2026-12-08\n",       # tomorrow
            "SYNTH_B,22,24,1.1,0.1,0,20,26,Doc ref,30-06-2026\n",
            "SYNTH_C,22,24,1.1,0.1,0,20,26,Doc ref,2026-02-30\n",
            "SYNTH_D,22,24,1.1,0.1,0,20,26,Doc ref,2025-08-31\n",       # > 15 months old -> stale, kept
            "SYNTH_E,22,24,1.1,0.1,0,20,26,Doc ref,2025-09-30\n"]      # inside 15 months
    r = fm.load(write(tmp_path, NF_HEAD + "".join(rows)), today=TODAY)
    assert set(r["rows"]) == {"SYNTH_D", "SYNTH_E"}
    text = " | ".join(r["problems"])
    assert "in the future" in text and "not an ISO date" in text and "not a real date" in text
    assert r["rows"]["SYNTH_D"]["stale"] is True and r["rows"]["SYNTH_D"]["flags"] == ["FUNDAMENTALS_STALE"]
    assert r["rows"]["SYNTH_E"]["stale"] is False and r["stale"] == ["SYNTH_D"]
    st = fm.status_entry(r)
    assert st["status"] == "stale" and "SYNTH_D" in st["error"] and st["rows"] == 2


def test_plausibility_ranges_reject_absurd_values_with_named_problem(tmp_path):
    rows = ["SYNTH_A,22,24,1.1,0.1,150,20,26,Doc ref,2026-06-30\n",      # pledge 150%
            "SYNTH_B,2200,24,1.1,0.1,0,20,26,Doc ref,2026-06-30\n",     # lost decimal point
            "SYNTH_C,22,24,1.1,75,0,20,26,Doc ref,2026-06-30\n",        # D/E 75
            "SYNTH_D,22,24,35,0.1,0,20,26,Doc ref,2026-06-30\n",        # OCF/PAT 35
            "SYNTH_E,22,24,1.1,0.1,0,-5,26,Doc ref,2026-06-30\n",       # negative PE
            "SYNTH_F,22,24,1.1,0.1,0,,,Doc ref,2026-06-30\n",           # blank PE is fine
            "SYNTH_G,abc,24,1.1,0.1,0,20,26,Doc ref,2026-06-30\n"]
    r = fm.load(write(tmp_path, NF_HEAD + "".join(rows)), today=TODAY)
    assert set(r["rows"]) == {"SYNTH_F"} and r["rows"]["SYNTH_F"]["pe"] is None
    text = " | ".join(r["problems"])
    for name in ("promoter_pledge_pct 150", "roe_pct 2200", "debt_to_equity 75", "ocf_to_pat 35", "pe -5",
                 "roe_pct 'abc' is not a number"):
        assert name in text


def test_unknown_column_is_a_problem(tmp_path):
    r = fm.load(write(tmp_path, NF_HEAD.replace(",pe,", ",p_e,") + GOOD), today=TODAY)   # typo in a column
    assert r["file_error"] and "missing column(s) pe" in r["file_error"]
    r2 = fm.load(write(tmp_path, NF_HEAD.replace("asof\n", "asof,remarks\n") + GOOD.replace("\n", ",x\n")),
                 today=TODAY)
    assert any("unknown column(s) remarks" in p for p in r2["problems"])
    assert "SYNTH_A" in r2["rows"]                                          # known columns still used
    assert fm.status_entry(r2)["status"] == "stale"


def test_financial_file_ranges_and_npa_logic(tmp_path):
    rows = ["SYNTH_BANK,1.8,16,1.4,0.4,17.5,0,2.6,2.9,Doc ref,2026-09-30\n",
            "SYNTH_B2,25,16,1.4,0.4,17.5,0,2.6,2.9,Doc ref,2026-09-30\n",     # ROA 25 > 20
            "SYNTH_B3,1.0,16,101,0.4,17.5,0,2.6,2.9,Doc ref,2026-09-30\n",    # GNPA 101
            "SYNTH_B4,1.0,16,1.0,2.0,17.5,0,2.6,2.9,Doc ref,2026-09-30\n",    # NNPA > GNPA
            "SYNTH_B5,1.0,16,1.0,0.5,140,0,,,Doc ref,2026-09-30\n"]           # CRAR 140
    r = fm.load(write(tmp_path, FIN_HEAD + "".join(rows)), today=TODAY)
    assert r["kind"] == "financial" and set(r["rows"]) == {"SYNTH_BANK"}
    text = " | ".join(r["problems"])
    assert "roa_pct 25" in text and "gnpa_pct 101" in text and "cannot exceed gross NPA" in text \
        and "crar_pct 140" in text
    st = fm.status_entry(r, [{"symbol": "SYNTH_BANK", "is_financial": True}, {"symbol": "SYNTH_X", "is_financial": True},
                             {"symbol": "SYNTH_A", "is_financial": False}])
    assert st["symbols_missing"] == ["SYNTH_X"]


def test_debt_to_equity_column_in_financial_file_is_unknown(tmp_path):
    r = fm.load(write(tmp_path, FIN_HEAD.replace("asof\n", "asof,debt_to_equity\n")), today=TODAY)
    assert any("unknown column(s) debt_to_equity" in p for p in r["problems"])


def test_symbol_in_both_files_rejected_in_both(tmp_path):
    a = fm.load(write(tmp_path, NF_HEAD + GOOD, "a.csv"), today=TODAY)
    b = fm.load(write(tmp_path, FIN_HEAD + "SYNTH_A,1.8,16,1.4,0.4,17.5,0,2.6,2.9,Doc ref,2026-09-30\n", "b.csv"),
                today=TODAY)
    merged = fm.merge([a, b])
    assert merged == {} and "more than one file" in a["problems"][0] and "more than one file" in b["problems"][0]


def test_check_cli_exit_codes_and_missing_symbols(tmp_path, capsys):
    wl = write(tmp_path, "symbol,is_financial\nSYNTH_A,no\nSYNTH_B,no\nSYNTH_BANK,yes\n", "wl.csv")
    good = write(tmp_path, NF_HEAD + GOOD, "good.csv")
    assert fm.main(["check", "--file", str(good), "--watchlist", str(wl)]) == 0
    out = capsys.readouterr().out
    assert "MISSING watchlist symbols with no usable row: SYNTH_B" in out and "RESULT CLEAN" in out
    assert fm.main(["check", "--file", str(good), "--watchlist", str(wl), "--require-all"]) == 1
    capsys.readouterr()
    bad = write(tmp_path, NF_HEAD + GOOD.replace(",0,20,", ",150,20,"), "bad.csv")
    assert fm.main(["check", "--file", str(bad), "--watchlist", "none"]) == 1
    assert "PROBLEM SYNTH_A" in capsys.readouterr().out


def test_check_flags_bank_row_in_non_financial_file(tmp_path, capsys):
    wl = write(tmp_path, "symbol,is_financial\nSYNTH_BANK,yes\n", "wl.csv")
    f = write(tmp_path, NF_HEAD + GOOD.replace("SYNTH_A", "SYNTH_BANK"), "f.csv")
    assert fm.main(["check", "--file", str(f), "--watchlist", str(wl)]) == 1
    assert "belongs in fundamentals_financials.csv" in capsys.readouterr().out


def test_check_on_real_header_only_files_is_clean(capsys):
    # OH-3 (G098): the retired 6-stock list is gone, so the default is no symbol check; the SYNTHETIC sample list
    # shows the MISSING lines
    assert fm.main(["check"]) == 0
    out = capsys.readouterr().out
    assert out.count("no sourced rows yet") == 2 and "MISSING" not in out
    wl = Path(fm.__file__).resolve().parent / "samples" / "SYNTHETIC_ONLY_watchlist.csv"
    assert fm.main(["check", "--watchlist", str(wl)]) == 0
    out = capsys.readouterr().out
    assert out.count("no sourced rows yet") == 2
    assert "SYNTH_BANK, SYNTH_BANK_B, SYNTH_BANK_C, SYNTH_NBFC_D, SYNTH_NBFC_E" in out
