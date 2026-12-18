"""Audit batch 3 (9 Dec 2026), CODE-10: failures that must be a status, never a crash.

  * a reply cut off part-way (http.client.IncompleteRead) is retried and ends as HttpError / FeedError;
  * a list that is not UTF-8 is a failed list (FETCH_FAILED, old snapshot kept);
  * one damaged store file costs one symbol (PRICE_SOURCE_FAILED, counted against coverage); the run goes on.
SYNTHETIC data only."""
import datetime as dt
import http.client
import json
import sys
from pathlib import Path

import pytest

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from decision_helpers import NOW, RF_CFG, env, run  # noqa: E402

import quality_lists  # noqa: E402
import validate_latest_json as vlj  # noqa: E402
from decision import prices  # noqa: E402
from news import feeds  # noqa: E402
from redflags import sources as rf_sources  # noqa: E402
from sources import net  # noqa: E402
from universe import constituents, store  # noqa: E402

CUT = http.client.IncompleteRead(b'{"par', 100)


class Resp:
    """A reply whose body can be cut off part-way."""

    def __init__(self, body=b"", fail=None, status=200):
        self.status, self.headers, self._b, self._fail = status, {}, body, fail

    def read(self):
        if self._fail is not None:
            raise self._fail
        return self._b

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def opener(replies, calls):
    it = iter(replies)

    def op(req, timeout=None):
        calls.append(req.full_url)
        return next(it)
    return op


def valid(res):
    errs = vlj.validate(res["doc"], require_version="2.1")
    assert not errs, errs[:10]
    return res["doc"]


# ---------------------------------------------------------------- transport
def test_net_request_retries_a_cut_off_body_then_raises_http_error():
    calls, sleeps = [], []
    with pytest.raises(net.HttpError, match="failed after 4 attempts.*IncompleteRead"):
        net.request("https://example.invalid/x", opener=opener([Resp(fail=CUT)] * 4, calls), sleep=sleeps.append)
    assert len(calls) == 4 and sleeps == [2.0, 4.0, 8.0]            # before: 1 attempt, IncompleteRead escaped


def test_net_request_recovers_when_the_retry_gets_the_whole_body():
    calls = []
    status, _, body = net.request("https://example.invalid/x", sleep=lambda s: None,
                                  opener=opener([Resp(fail=CUT), Resp(b'{"ok": true}')], calls))
    assert (status, body, len(calls)) == (200, '{"ok": true}', 2)


@pytest.mark.parametrize("err", [http.client.IncompleteRead(b"x", 9), http.client.RemoteDisconnected("closed"),
                                 http.client.BadStatusLine("garbage"), TimeoutError("slow"), ConnectionResetError()])
def test_every_transport_error_leaves_net_as_http_error(err):
    with pytest.raises(net.HttpError):
        net.request("https://example.invalid/x", retries=1, sleep=lambda s: None,
                    opener=opener([Resp(fail=err)] * 2, []))


def test_constituents_get_bytes_retries_a_cut_off_body(monkeypatch):
    calls = []
    monkeypatch.setattr("urllib.request.urlopen", opener([Resp(fail=CUT), Resp(b"Company Name,...")], calls))
    assert constituents.get_bytes("https://example.invalid/list.csv", sleep=lambda s: None) == (200, b"Company Name,...")
    calls.clear()
    monkeypatch.setattr("urllib.request.urlopen", opener([Resp(fail=CUT)] * 4, calls))
    with pytest.raises(net.HttpError, match="IncompleteRead"):
        constituents.get_bytes("https://example.invalid/list.csv", sleep=lambda s: None)
    assert len(calls) == 4


def test_headline_feed_cut_off_is_a_feed_error_and_the_run_marks_the_feed_failed():
    calls = []
    with pytest.raises(feeds.FeedError, match="IncompleteRead"):
        feeds.http_get("https://example.invalid/rss", user_agent="t", timeout=1, sleep=lambda s: None,
                       opener=opener([Resp(fail=CUT)] * 2, calls))
    assert len(calls) == 2


def test_red_flag_source_cut_off_is_a_failed_status():
    cfg = next(s for s in RF_CFG["sources"] if s.get("enabled"))

    def cut(url):
        raise http.client.IncompleteRead(b"<rss", 500)
    items, st = rf_sources.read_source(cfg, http=cut)
    assert items == [] and st["status"] == "failed" and "IncompleteRead" in st["error"]


def test_engine_run_survives_cut_off_red_flag_sources(tmp_path):
    """The audit's t10: IncompleteRead from every official source crashed pipeline.run."""
    def cut(url):
        raise http.client.IncompleteRead(b"<rss", 500)
    doc = valid(run(env(tmp_path), redflag_http=cut))
    src = doc["pipeline_status"]["sources"]
    assert all(src[f"red_flags_{k}"]["status"] == "failed"
               for k in ("sebi_rss", "rbi_press_releases", "ibbi_public_announcements"))
    assert src["red_flags_official"]["status"] != "ok"


# ---------------------------------------------------------------- lists that are not UTF-8
BAD_LIST = b"Company Name,Industry,Symbol,Series,ISIN Code\nNestl\xe9 India,FMCG,NESTLEIND,EQ,INE239A01024\n"


def test_non_utf8_list_is_a_problem_not_a_crash():
    with pytest.raises(constituents.ConstituentError, match="not UTF-8 text"):
        constituents.parse(BAD_LIST)
    spec = next(iter(quality_lists.load_config()["lists"].values()))
    syms, problems = quality_lists.check_list(BAD_LIST, spec)
    assert syms == set() and problems and "not UTF-8" in problems[0]


def test_quality_list_refresh_with_non_utf8_bytes_is_fetch_failed(tmp_path):
    rep = quality_lists.refresh(tmp_path / "quality_lists", now=NOW, run_id="t", force=True,
                                request=lambda url: (200, BAD_LIST), work_dir=tmp_path / "work")
    assert rep["status"] == "FETCH_FAILED" and "old snapshot kept" in rep["detail"] and "not UTF-8" in rep["detail"]


def test_constituent_fetch_all_records_a_non_utf8_list_as_failed(tmp_path):
    log = constituents.fetch_all(tmp_path, request=lambda url: (200, BAD_LIST),
                                 now=constituents.dt.datetime(2026, 12, 18, 10, 0, tzinfo=constituents.IST))
    assert log["lists"] and all(e["status"] == "failed" and "not UTF-8" in e["error"] for e in log["lists"].values())


# ---------------------------------------------------------------- damaged store files
def test_read_bars_checked_reports_instead_of_raising(tmp_path):
    good = tmp_path / "raw" / "A.csv.gz"
    store.write_gz(good, store.to_csv_bytes([{"date": "2026-12-04", "series": "EQ", "close": 1.0}], store.RAW_COLUMNS))
    bars, err = store.read_bars_checked(good)
    assert err is None and bars[0]["date"] == "2026-12-04"
    assert store.read_bars_checked(tmp_path / "raw" / "MISSING.csv.gz") == ([], None)      # no file: not an error
    data = good.read_bytes()
    cut = tmp_path / "raw" / "CUT.csv.gz"
    cut.write_bytes(data[:len(data) // 2])
    assert store.read_bars_checked(cut)[0] == [] and store.read_bars_checked(cut)[1].startswith("EOFError")
    junk = tmp_path / "raw" / "JUNK.csv.gz"
    junk.write_bytes(b"not a gzip file")
    assert store.read_bars_checked(junk)[1].startswith("BadGzipFile")
    with pytest.raises(EOFError):
        store.read_bars(cut)                                       # the market_data job's reader stays loud


def damage(e, kind, sym, how="cut"):
    p = (store.adj_path if kind == "adj" else store.raw_path if kind == "raw" else store.index_path)(Path(e["store"]), sym)
    data = p.read_bytes()
    p.write_bytes(data[:len(data) // 2] if how == "cut" else b"not a gzip file")


@pytest.mark.parametrize("kind,how", [("adj", "cut"), ("raw", "junk"), ("raw", "cut")])
def test_one_damaged_file_costs_one_symbol_and_the_run_goes_on(tmp_path, kind, how):
    e = env(tmp_path)
    base = valid(run(e))
    damage(e, kind, "SYN001", how)
    doc = valid(run(e))                                            # before: EOFError / BadGzipFile traceback
    row = next(w for w in doc["watchlist"] if w["symbol"] == "SYN001")
    assert row["decision"] == "INSUFFICIENT_DATA" and row["rank"] is None
    if kind == "adj":
        assert row["reasons"] == ["PRICE_SOURCE_FAILED"] and row["flags"] == []     # a known code; no new flag
    assert row["components"] == {}                                 # no close is published for it (never invented)
    st, st0 = (d["pipeline_status"]["sources"]["market_data_store"] for d in (doc, base))
    assert st["unreadable_files"] == 1 and st0["unreadable_files"] == 0
    assert f"{kind}/SYN001" in st["error"] and "1 store file(s) unreadable" in st["error"]
    assert st["coverage_symbols"] == st0["coverage_symbols"] - 1 and st["coverage_universe"] == st0["coverage_universe"]
    assert doc["model"]["ranked_count"] >= base["model"]["ranked_count"] - 1
    assert "SYN001" not in doc["price_history"]["closes"]
    assert not any(a["symbol"] == "SYN001" and a["action"] == "BUY" for a in doc["actions"])


def test_damaged_file_of_a_held_stock_is_watch_data_not_a_crash_or_a_sell(tmp_path):
    e = env(tmp_path)
    damage(e, "adj", "SYNROCKT")                                   # a model-portfolio position
    doc = valid(run(e))
    a = next(x for x in doc["actions"] if x["symbol"] == "SYNROCKT")
    assert (a["action"], a["rule"]) == ("WATCH", "DATA") and "No close for SYNROCKT" in a["reason"]


def test_many_damaged_files_make_the_store_incomplete_no_new_buys(tmp_path):
    e = env(tmp_path)
    for i in range(1, 12):
        damage(e, "raw", f"SYN{i:03d}")
    doc = valid(run(e))
    fr = doc["freshness"]
    assert "STORE_INCOMPLETE" in fr["no_new_buys_reasons"] and fr["is_stale"]
    assert not any(a["action"] == "BUY" for a in doc["actions"])
    assert doc["pipeline_status"]["sources"]["market_data_store"]["unreadable_files"] == 11


def test_damaged_index_file_means_regime_unknown_not_a_crash(tmp_path):
    e = env(tmp_path)
    damage(e, "index", prices.REGIME_INDEX_FILE, "junk")
    doc = valid(run(e))
    assert doc["regime"]["state"] == "UNKNOWN" and "REGIME_UNKNOWN" in doc["freshness"]["no_new_buys_reasons"]
    assert doc["pipeline_status"]["sources"]["nse_mcp_index"]["status"] == "failed"
    assert not any(a["action"] == "BUY" for a in doc["actions"])


def test_price_store_lists_unreadable_files_and_a_bad_manifest_is_a_store_error(tmp_path):
    e = env(tmp_path)
    damage(e, "adj", "SYN002")
    ps = prices.PriceStore(e["store"])
    assert ps.adj("SYN002") == [] and ps.file_unreadable("SYN002").startswith("adj EOFError")
    assert ps.file_unreadable("SYN003") is None and list(ps.unreadable) == ["adj/SYN002"]
    assert ps.calendar(["SYN001", "SYN002", "SYN003"])              # the calendar is still built
    (Path(e["store"]) / "manifest.json").write_text(json.dumps([1, 2]))
    with pytest.raises(prices.StoreError):
        prices.PriceStore(e["store"])
    assert dt.date(2026, 12, 7) == NOW.date()
