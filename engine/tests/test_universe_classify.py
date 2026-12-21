"""NF-3 (old B3-3): the NSE equity symbol master (G018) and the sectoral industry lists (G017). Offline: every MCP
reply and every niftyindices list is a FIXTURE built here (SYNTHETIC symbols), never real market data."""
from __future__ import annotations

import csv
import datetime as dt
import json
import subprocess
from pathlib import Path

import pytest

from universe import classify, constituents, symbol_master as sm

ENGINE = Path(__file__).resolve().parents[1]
REPO = ENGINE.parent
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
NOW = dt.datetime(2026, 12, 16, 19, 10, tzinfo=IST)


def synthetic_symbols() -> dict:
    """~3,000 SYNTHETIC symbols; 'S' holds 1,400 so the empty prefix, 'S' and 'SA' all come back full (500)."""
    out = {}
    for c in "ABCDEFGHIJKLMNOPQRTUVWXYZ":
        for i in range(62):
            out[f"{c}X{i:03d}"] = "EQ"
    for i in range(900):
        out[f"SA{i:04d}"] = "EQ" if i % 7 else "BE"
    for i in range(500):
        out[f"SB{i:03d}"] = "EQ"
    out["OMAXE"] = "EQ"
    out["M&M"] = "EQ"
    out["BAJAJ-AUTO"] = "EQ"
    return out


class FakeMcp:
    """cm_get_equity_stocks: prefix filter, at most `limit` rows (sorted, as a cache would); cm_get_allstocks_status."""

    def __init__(self, symbols, *, count=None, fail_prefix=None, page_max=500):
        self.symbols, self.count, self.fail_prefix, self.page_max = symbols, count, fail_prefix, page_max
        self.calls = []

    def __call__(self, tool, args):
        self.calls.append((tool, dict(args)))
        if tool == "cm_get_allstocks_status":
            n = len(self.symbols) if self.count is None else self.count
            return {"available": True, "segmentCounts": {"EQUITY": n, "SME": 1}}
        assert tool == "cm_get_equity_stocks"
        p = args["symbolFilter"]
        if p == self.fail_prefix:
            raise RuntimeError("HTTP 503")
        hits = sorted(s for s in self.symbols if s.startswith(p))[: min(args["limit"], self.page_max)]
        return {"segment": "EQUITY", "returned": len(hits),
                "stocks": [{"type": "CM", "symbol": s, "series": self.symbols[s], "lastTradedPrice": 1.0} for s in hits]}


def test_symbol_master_splits_full_prefix(tmp_path):
    syms = synthetic_symbols()
    fake = FakeMcp(syms)
    st = sm.refresh(tmp_path, fake, now=NOW)
    assert st["status"] == "OK", st
    rows = sm.read_csv(tmp_path / sm.CSV_NAME)
    assert {r["symbol"]: r["series"] for r in rows} == syms
    assert list(rows[0]) == ["symbol", "name", "series"]
    assert "" in st["split_prefixes"] and "S" in st["split_prefixes"] and "SA" in st["split_prefixes"]
    # every call asked for at most 500 rows; every full reply was split further
    eq_calls = [a for t, a in fake.calls if t == "cm_get_equity_stocks"]
    assert all(a["limit"] == 500 for a in eq_calls)
    asked = {a["symbolFilter"] for a in eq_calls}
    for p in st["split_prefixes"]:
        assert all(p + c in asked for c in sm.ALPHABET)
    assert st["count_check"].startswith("equal to")
    assert st["series"]["BE"] == sum(1 for v in syms.values() if v == "BE")


def test_symbol_master_count_mismatch_keeps_old_file(tmp_path):
    syms = synthetic_symbols()
    assert sm.refresh(tmp_path, FakeMcp(syms), now=NOW)["status"] == "OK"
    before = (tmp_path / sm.CSV_NAME).read_bytes()
    smaller = dict(list(syms.items())[:-40])
    st = sm.refresh(tmp_path, FakeMcp(smaller, count=len(syms)), now=NOW + dt.timedelta(days=1))
    assert st["status"] == "FAILED" and st["kept_previous"] is True
    assert "EQUITY segment holds" in st["detail"]
    assert (tmp_path / sm.CSV_NAME).read_bytes() == before            # never a partial list
    assert st["last_ok_at_ist"] == NOW.isoformat(timespec="seconds")   # the age of the good list stays visible


def test_symbol_master_failed_call_keeps_old_file_and_says_so(tmp_path):
    syms = synthetic_symbols()
    sm.refresh(tmp_path, FakeMcp(syms), now=NOW)
    before = (tmp_path / sm.CSV_NAME).read_bytes()
    st = sm.refresh(tmp_path, FakeMcp(syms, fail_prefix="SB"), now=NOW)
    assert st["status"] == "FAILED" and "HTTP 503" in st["detail"] and "kept unchanged" in st["note"]
    assert (tmp_path / sm.CSV_NAME).read_bytes() == before


def test_symbol_master_first_failure_writes_no_csv(tmp_path):
    st = sm.refresh(tmp_path, FakeMcp(synthetic_symbols(), fail_prefix=""), now=NOW)
    assert st["status"] == "FAILED" and st["kept_previous"] is False
    assert not (tmp_path / sm.CSV_NAME).exists()
    assert json.loads((tmp_path / sm.STATUS_NAME).read_text())["status"] == "FAILED"


def test_symbol_master_without_segment_count_uses_floor(tmp_path):
    class NoCount(FakeMcp):
        def __call__(self, tool, args):
            if tool == "cm_get_allstocks_status":
                raise RuntimeError("tool not found")
            return super().__call__(tool, args)
    syms = synthetic_symbols()
    assert sm.refresh(tmp_path, NoCount(syms), now=NOW)["status"] == "OK"
    st = sm.refresh(tmp_path, NoCount(dict(list(syms.items())[:2600])), now=NOW)   # < 90% of the old file
    assert st["status"] == "FAILED" and "floor" in st["detail"]


def test_symbol_master_rejects_a_reply_that_is_not_prefix_filtered(tmp_path):
    class Ignores(FakeMcp):
        def __call__(self, tool, args):
            if tool == "cm_get_equity_stocks":
                args = {**args, "symbolFilter": ""}
            return super().__call__(tool, args)
    st = sm.refresh(tmp_path, Ignores(synthetic_symbols()), now=NOW)
    assert st["status"] == "FAILED" and "does not start with the prefix" in st["detail"]


def test_symbol_master_names_only_from_official_lists(tmp_path):
    lists = tmp_path / "lists"
    lists.mkdir()
    (lists / "ind_niftytotalmarket_list.csv").write_text(
        "Company Name,Industry,Symbol,Series,ISIN Code\nOmaxe Ltd.,Realty,OMAXE,EQ,INE800H01010\n", encoding="utf-8")
    contract = tmp_path / "nifty500.csv"
    with contract.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(classify.OUTPUT_COLUMNS)
        w.writerow(["M&M", "Mahindra & Mahindra Ltd.", "INE101A01026", "EQ"] + [""] * 9)
    names = sm.load_names([contract], [lists])
    assert names == {"M&M": "Mahindra & Mahindra Ltd.", "OMAXE": "Omaxe Ltd."}
    out = tmp_path / "out"
    st = sm.refresh(out, FakeMcp(synthetic_symbols()), names=names, now=NOW)
    rows = {r["symbol"]: r for r in sm.read_csv(out / sm.CSV_NAME)}
    assert rows["OMAXE"]["name"] == "Omaxe Ltd." and rows["M&M"]["name"] == "Mahindra & Mahindra Ltd."
    assert rows["AX000"]["name"] == ""                                 # no official name: empty, never guessed
    assert st["names_filled"] == 2


def test_symbol_master_warns_when_names_go_missing(tmp_path, capsys):
    """07-5: fewer names than the last run (more than 10%), or the names list failed -> a NAMES_WARNING line."""
    from universe import constituents
    lists, out = tmp_path / "lists", tmp_path / "out"
    lists.mkdir()
    head = "Company Name,Industry,Symbol,Series,ISIN Code\n"
    syms = [s for s in synthetic_symbols()][:40]

    def go(n, status="ok"):
        (lists / "ind_niftytotalmarket_list.csv").write_text(
            head + "".join(f"{s} Ltd.,Realty,{s},EQ,INE{i:03d}H01010\n" for i, s in enumerate(syms[:n])), encoding="utf-8")
        (lists / "fetch_log.json").write_text(json.dumps({"lists": {constituents.NAMES_LIST: {
            "file": "ind_niftytotalmarket_list.csv", "status": status}}}))
        assert sm.main(["refresh", "--dir", str(out), "--names-dir", str(lists)], call=FakeMcp(synthetic_symbols())) == 0
        return [ln for ln in capsys.readouterr().out.splitlines() if ln.startswith("NAMES_WARNING")]
    assert go(40) == [] and go(37) == []                                # 7.5% fewer: no warning
    assert "30 now, 37 " in go(30)[0]
    assert any("failed" in w for w in go(30, "failed"))
    wf = (REPO / ".github" / "workflows" / "market_data.yml").read_text(encoding="utf-8")
    assert "^NAMES_WARNING" in wf


def test_a_classification_fault_is_a_warning_never_a_red_price_job():
    """07-4: classify's result goes only to the log branch; as a red job it stopped the evening run."""
    wf = (REPO / ".github" / "workflows" / "market_data.yml").read_text(encoding="utf-8")
    line = next(ln for ln in wf.splitlines() if "CLASSIFY_RC:-missing" in ln)
    assert "::warning::" in line and "bad=1" not in line and "::error::" not in line


def test_install_checks_age_and_size(tmp_path):
    src = tmp_path / "md"
    sm.refresh(src, FakeMcp(synthetic_symbols()), now=NOW)
    dest = tmp_path / "repo" / "nse_equity_symbols.csv"
    ok, msg = sm.install(src, dest, now=NOW + dt.timedelta(days=15))
    assert not ok and "days old" in msg and not dest.exists()
    ok, msg = sm.install(src, dest, now=NOW + dt.timedelta(hours=20))
    assert ok and dest.read_bytes() == (src / sm.CSV_NAME).read_bytes()
    assert not sm.install(tmp_path / "empty", dest, now=NOW)[0]


def test_install_from_git_reads_branch_market_data(tmp_path):
    src = tmp_path / "md"
    sm.refresh(src, FakeMcp(synthetic_symbols()), now=NOW)
    seen = []

    def runner(cmd, **kw):
        seen.append(cmd)
        if cmd[3] == "fetch":
            assert cmd[-1] == "market-data"
            return subprocess.CompletedProcess(cmd, 0, "", "")
        name = cmd[-1].split(":", 1)[1]
        return subprocess.CompletedProcess(cmd, 0, (src / name).read_text(encoding="utf-8"), "")
    dest = tmp_path / "repo" / "x.csv"
    ok, msg = sm.install_from_git(tmp_path, dest, runner=runner, now=NOW)
    assert ok, msg
    assert dest.read_bytes() == (src / sm.CSV_NAME).read_bytes()

    def no_branch(cmd, **kw):
        return subprocess.CompletedProcess(cmd, 128 if cmd[3] == "fetch" else 0, "", "couldn't find remote ref")
    ok, msg = sm.install_from_git(tmp_path, tmp_path / "y.csv", runner=no_branch, now=NOW)
    assert not ok and "failed" in msg and not (tmp_path / "y.csv").exists()


def test_reader_prepare_line_never_fails():
    from news import session_mode
    line = session_mode.equity_list_line(installer=lambda repo: (_ for _ in ()).throw(OSError("no git")))
    assert line.startswith("NSE equity list (NF-3): not installed")
    assert "installed - ok" in session_mode.equity_list_line(installer=lambda repo: (True, "ok"))


def test_resolver_loads_the_master_without_code_change_and_both_readers_agree(tmp_path):
    """NF-2's factory reads the file NF-3 writes (same path key, same columns); the Claude reader's and the
    gemini-import resolvers give the same record for every name."""
    from news import gemini_import, session_mode
    cfg = json.loads((ENGINE / "config" / "news_reader.json").read_text(encoding="utf-8"))
    syms = synthetic_symbols()
    syms["SPICEJETX"] = "EQ"                     # SYNTHETIC; the real SPICEJET is absent from the list
    sm.refresh(tmp_path, FakeMcp(syms), names={"OMAXE": "Omaxe Ltd."}, now=NOW)
    assert cfg["resolver"]["nse_equity_list"] == "engine/config/universe/nse_equity_symbols.csv"
    assert sm.DEST == REPO / cfg["resolver"]["nse_equity_list"]
    r = cfg["resolver"]
    cfg2 = {**cfg, "resolver": {**r, "symbol_master": str(REPO / r["symbol_master"]),
                                "aliases": str(REPO / r["aliases"]), "ambiguous": str(REPO / r["ambiguous"]),
                                "nse_equity_list": str(tmp_path / sm.CSV_NAME)}}
    claude = session_mode.make_resolver(cfg2, tmp_path)
    gemini = gemini_import.make_resolver(cfg2, tmp_path)
    cases = [("Omaxe", None), ("Omaxe Ltd", None), ("SpiceJet", None), ("Reliance Industries", None),
             ("Some Unknown Co", None), ("Tata Motors", None)]
    for text, tick in cases:
        assert claude.resolve(text, tick) == gemini.resolve(text, tick), text
    assert claude.resolve("Omaxe Ltd")["status"] == "ALL_NSE_NAME"
    assert claude.resolve("Omaxe")["nse_symbol"] == "OMAXE"
    assert claude.resolve("SpiceJet")["status"] == "NOT_IN_NSE_EQUITY_LIST"


def test_symbol_master_file_is_never_committed():
    ign = (REPO / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert "engine/config/universe/nse_equity_symbols.csv" in ign


def test_market_data_job_has_the_symbol_master_step():
    wf = (REPO / ".github" / "workflows" / "market_data.yml").read_text(encoding="utf-8")
    assert "engine/universe/symbol_master.py refresh --dir" in wf
    i_step, i_backfill = wf.index("NSE equity symbol master"), wf.index("Backfill / incremental update")
    assert i_step < i_backfill                    # written before the store pushes
    daily = (REPO / ".github" / "workflows" / "daily_run.yml").read_text(encoding="utf-8")
    assert "symbol_master.py install --from .data/market-data" in daily and "--refresh-if-older-hours 30" in daily
    gem = (REPO / ".github" / "workflows" / "gemini_import.yml").read_text(encoding="utf-8")
    assert gem.index("symbol_master.py install --git") < gem.index("gemini_import.py run")


# ---------------------------------------------------------------- G017 sectoral industry lists
def _list_csv(rows):
    lines = ["Company Name,Industry,Symbol,Series,ISIN Code"]
    lines += [f"{n},{ind},{s},EQ,{isin}" for n, ind, s, isin in rows]
    return ("\n".join(lines) + "\n").encode()


def test_sectoral_list_fills_industry(tmp_path):
    structure = classify.load_structure()
    universe = constituents.parse(_list_csv([
        ("Alpha Cement Ltd.", "Construction Materials", "ACEM", "INE000A01011"),
        ("Beta Hospitals Ltd.", "Healthcare", "BHOSP", "INE000A01029"),
        ("Gamma Pharma Ltd.", "Healthcare", "GPHAR", "INE000A01037"),
        ("Delta Stores Ltd.", "Consumer Services", "DSTOR", "INE000A01045"),
        ("Epsilon Tiles Ltd.", "Construction Materials", "ETILE", "INE000A01052"),
        ("Zeta Bank Ltd.", "Capital Goods", "ZWRONG", "INE000A01060"),
    ]))
    src = constituents.load_sources()
    lists = {}
    for key, rows in (("nifty_cement", [("Alpha Cement Ltd.", "Construction Materials", "ACEM", "INE000A01011"),
                                        ("Zeta", "Capital Goods", "ZWRONG", "INE000A01060")]),
                      ("nifty_hospitals", [("Beta Hospitals Ltd.", "Healthcare", "BHOSP", "INE000A01029")]),
                      ("nifty_pharma", [("Gamma Pharma Ltd.", "Healthcare", "GPHAR", "INE000A01037")]),
                      ("nifty_retail", [("Delta Stores Ltd.", "Consumer Services", "DSTOR", "INE000A01045")])):
        spec = src["lists"][key]
        name = spec["url"].rsplit("/", 1)[-1]
        (tmp_path / name).write_bytes(_list_csv(rows))
    (tmp_path / "fetch_log.json").write_text("{}", encoding="utf-8")
    lists, missing = classify.load_lists(tmp_path, src)
    out, cov = classify.build(universe, lists, structure, asof="2026-12-16", universe_file="x.csv")
    got = {r["symbol"]: (r["industry"], r["basic_industry"]) for r in out}
    assert got["ACEM"] == ("Cement & Cement Products", "Cement & Cement Products")
    assert got["BHOSP"] == ("Healthcare Services", "Hospital")
    assert got["GPHAR"] == ("Pharmaceuticals & Biotechnology", "")
    assert got["DSTOR"] == ("Retailing", "")
    assert got["ETILE"] == ("", "")                                   # in no list: stays empty with a reason
    assert got["ZWRONG"] == ("", "")                                  # scope-fixed: sector must match the list's
    assert any(c["symbol"] == "ZWRONG" and "nifty_cement" in c["issue"] for c in cov["conflicts"])
    acem = next(r for r in out if r["symbol"] == "ACEM")
    assert "ind_NiftyCement_list.csv" in acem["classification_source"]
    assert cov["filled"]["industry"] == 4


def test_industry_lists_are_scope_fixed_in_sources():
    src = constituents.load_sources()
    structure = classify.load_structure()
    found = 0
    for key, spec in src["lists"].items():
        if spec.get("role") != "industry":
            continue
        found += 1
        sec, ind = spec["sector"], spec["industry"]
        assert ind in structure["industries"][sec], key            # the industry belongs to the stated sector
        if spec.get("basic_industry"):
            assert spec["basic_industry"] in structure["industries"][sec][ind], key
        assert spec["scope_quote"] and spec["page_url"].startswith("https://www.niftyindices.com/")
        assert spec["url"].startswith("https://www.niftyindices.com/IndexConstituent/")
    assert found >= 4
    assert src["lists"]["nifty_total_market"]["role"] == "names"


def test_nifty_pharma_scope_is_read_from_the_methodology_document():
    """G224 (D103 (6)): the Nifty Pharma scope is checked against NSE Indices' own methodology document (url, read
    date, the exact words); the list stays an industry source for Pharmaceuticals & Biotechnology, no basic industry."""
    spec = constituents.load_sources()["lists"]["nifty_pharma"]
    assert spec["role"] == "industry" and spec["sector"] == "Healthcare"
    assert spec["industry"] == "Pharmaceuticals & Biotechnology" and spec["basic_industry"] is None
    assert spec["methodology_url"] == "https://www.niftyindices.com/Methodology/Method_NIFTY_Equity_Indices.pdf"
    assert "18 Dec 2026" in spec["methodology_read"] and "November 2026" in spec["methodology_read"]
    assert "manufacturing of pharmaceuticals and biotechnology" in spec["methodology_quote"]
    assert "VERIFY" not in spec["scope_note"]


def test_symbol_master_merges_duplicate_rows_when_every_row_is_covered(tmp_path):
    """A segment count that counts a symbol twice (16 Dec 2026 probe: 3,171 symbols, count 3,175) passes only when
    the disjoint leaf replies hold exactly that many rows; the duplicates are named in the status."""
    class Dups(FakeMcp):
        def __call__(self, tool, args):
            out = super().__call__(tool, args)
            if tool == "cm_get_equity_stocks" and args["symbolFilter"] == "O" and len(out["stocks"]) < 500:
                out["stocks"] = out["stocks"] + [dict(r) for r in out["stocks"] if r["symbol"] == "OMAXE"]
            return out
    syms = synthetic_symbols()
    st = sm.refresh(tmp_path, Dups(syms, count=len(syms) + 1), now=NOW)
    assert st["status"] == "OK", st
    assert st["duplicate_rows"] == ["OMAXE:EQ/EQ"] and st["rows"] == len(syms)
    assert "duplicate" in st["count_check"]
    st = sm.refresh(tmp_path, FakeMcp(syms, count=len(syms) + 1), now=NOW)     # a row really missing: refused
    assert st["status"] == "FAILED" and "first characters seen" in st["detail"]


def test_committed_snapshot_has_the_nf3_industry_coverage():
    """G017 (Jay's NF-3): the committed nifty500.csv was rebuilt from the market-data job's list bytes
    (lists_2026-12-16, run 49808423448): industry 195 of 500 rows, basic industry 63 (before: 143 / 44)."""
    rows = classify.read_universe(constituents.CONFIG_DIR / "nifty500.csv")
    assert len(rows) == 500
    assert sum(1 for r in rows if r["industry"]) >= 195
    assert sum(1 for r in rows if r["basic_industry"]) >= 63
    cov = json.loads((constituents.CONFIG_DIR / "classification_coverage.json").read_text(encoding="utf-8"))
    assert cov["filled"]["industry"] == sum(1 for r in rows if r["industry"])
    assert cov["filled"]["basic_industry"] == sum(1 for r in rows if r["basic_industry"])
    assert cov["conflicts"] == []


def test_committed_snapshot_is_reproducible_from_its_list_bytes(tmp_path):
    """Regenerating from the dated lists folder named in the manifest gives the committed csv byte for byte."""
    man = json.loads((constituents.CONFIG_DIR / "nifty500_manifest.json").read_text(encoding="utf-8"))
    raw = constituents.CONFIG_DIR / man["file"]
    out = tmp_path / "nifty500.csv"
    rc = classify.main(["build", "--nifty500", str(raw), "--lists-dir", str(raw.parent), "--asof",
                        rows_asof(), "--out", str(out), "--coverage", str(tmp_path / "cov.json")])
    assert rc == 0
    assert out.read_bytes() == (constituents.CONFIG_DIR / "nifty500.csv").read_bytes()


def rows_asof() -> str:
    return classify.read_universe(constituents.CONFIG_DIR / "nifty500.csv")[0]["asof"]
