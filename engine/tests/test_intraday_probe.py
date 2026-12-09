"""W3.6 intraday probe: offline tests with replies shaped like the NSE cm-market MCP answers recorded on
9 Dec 2026 (cm_get_index_quote NIFTY 50 nseTimestamp '09-Dec-2026 09:08:32'; cm_get_stock_quote RELIANCE
latestTimestamp '2026-12-08 16:00:27' before the open)."""
import datetime as dt

import intraday_probe as ip

UTC = dt.timezone.utc


class FakeClient:
    """Answers like the cm-market MCP; index time and value follow a script per sample."""

    def __init__(self, ticks):
        self.ticks, self.i, self.server_info = ticks, -1, {"name": "fake"}

    def initialize(self):
        return self.server_info

    def _rpc(self, method, params):
        assert method == "tools/list"
        return {"tools": [{"name": "cm_get_index_quote"}, {"name": "cm_get_stock_quote"}]}

    def call(self, tool, args):
        if tool == "cm_get_data_status":
            self.i += 1
            return {"crawlIntervalMinutes": 5}
        ts, last = self.ticks[self.i]
        if tool == "cm_get_index_quote":
            return {"nseTimestamp": ts.strftime("%d-%b-%Y %H:%M:%S"), "updatedAt": "x",
                    "index": {"indexName": "NIFTY 50", "last": last}}
        return {"updatedAt": "x", "stock": {"symbol": args["symbol"], "series": "EQ", "lastTradedPrice": last / 20,
                                            "latestTimestamp": ts.strftime("%Y-%m-%d %H:%M:%S"), "volume": 1}}


def clock(times):
    it = iter(times)
    return lambda: next(it)


def ist(h, m, s=0, day=9):
    return dt.datetime(2026, 12, day, h, m, s, tzinfo=ip.IST)


def test_parse_both_nse_timestamp_formats():
    assert ip.parse_nse_ts("09-Dec-2026 09:08:32") == ist(9, 8, 32)
    assert ip.parse_nse_ts("2026-12-08 16:00:27") == dt.datetime(2026, 12, 8, 16, 0, 27, tzinfo=ip.IST)
    assert ip.parse_nse_ts("") is None and ip.parse_nse_ts("garbage") is None


def test_market_hours_weekday_holiday_and_edges():
    assert ip.market_open(ist(9, 15).astimezone(UTC))
    assert ip.market_open(ist(15, 30).astimezone(UTC))
    assert not ip.market_open(ist(9, 14).astimezone(UTC))
    assert not ip.market_open(ist(15, 31).astimezone(UTC))
    assert not ip.market_open(ist(11, 0, day=12).astimezone(UTC))            # Saturday
    assert not ip.market_open(ist(11, 0, day=25).astimezone(UTC), {"2026-12-25"})


def test_holidays_read_only_from_years_section():
    h = ip.load_holidays()
    assert "2026-12-25" in h and "2026-12-07" not in h     # 2026-12-07 is 'fetched_on', not a holiday


def test_live_data_gives_yes():
    runner = [ist(10, 0, 20), ist(10, 1, 50)]
    c = FakeClient([(ist(10, 0, 0), 25900.0), (ist(10, 1, 30), 25910.5)])
    rep = ip.run(c, 2, 90, now=clock([t.astimezone(UTC) for t in runner]), sleep=lambda s: None, holidays=set())
    assert rep["verdict"] == "YES", rep
    assert rep["index_delay_s"] == {"min": 20, "max": 20} and rep["values_moved"]
    assert rep["tools_listed"] == ["cm_get_index_quote", "cm_get_stock_quote"]


def test_stale_data_in_market_hours_gives_no():
    runner = [ist(10, 0, 0), ist(10, 1, 30)]
    old = ist(16, 0, 0, day=8)
    c = FakeClient([(old, 25935.35), (old, 25935.35)])
    rep = ip.run(c, 2, 90, now=clock([t.astimezone(UTC) for t in runner]), sleep=lambda s: None, holidays=set())
    assert rep["verdict"] == "NO"
    assert any("behind the runner clock" in p for p in rep["problems"])
    assert any("no value changed" in p for p in rep["problems"])


def test_outside_market_hours_proves_nothing():
    runner = [ist(8, 0, 0), ist(8, 1, 30)]
    c = FakeClient([(ist(8, 0, 0), 1.0), (ist(8, 1, 0), 2.0)])
    rep = ip.run(c, 2, 90, now=clock([t.astimezone(UTC) for t in runner]), sleep=lambda s: None, holidays=set())
    assert rep["verdict"] == "NOT_MARKET_HOURS"


def test_unreachable_endpoint():
    class Down(FakeClient):
        def _rpc(self, method, params):
            raise ip.McpError("HTTP 503")

        def call(self, tool, args):
            raise ip.net.HttpError("down")
    rep = ip.run(Down([]), 1, 0, now=lambda: ist(10, 0).astimezone(UTC), sleep=lambda s: None, holidays=set())
    assert rep["verdict"] == "UNREACHABLE"
    assert rep["tools_listed"].startswith("tools/list failed")
