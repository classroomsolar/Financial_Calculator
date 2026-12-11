"""Point-in-time index membership rebuilt from NSE Indices press releases (Step 4). Standard library only.

Plain words: niftyindices.com publishes only TODAY's member lists, but every change (a semi-annual review
or an interim replacement) is announced in a dated press release. Starting from today's official lists we
undo each change, newest first: the list just BEFORE a change = the list after it, minus the stocks it
included, plus the stocks it excluded. That gives who was a member on every past date, without ever using
today's membership for a past date.

Inputs
  engine/config/index_membership_history.json        releases (source URL, effective date, excluded/included),
                                                       renames, index launch dates, inferred gaps (VERIFY)
  engine/config/universe/lists_2026-12-07/ind_nifty500list.csv     today's Nifty 500 (exact bytes, manifest)
  engine/config/quality_lists/2026-12-08/                           today's 4 quality lists + 3 parents

Self-checks (`anomalies`): an included stock must be a member just after its change and an excluded stock
must not; any break means a missed release, a rename or an extraction error, and is reported, never hidden.
Forward replay of every change from the oldest rebuilt state must give today's lists exactly (tested).

Semantics: a change with effective_date E applies to every session on or after E (NSE: "effective from E,
close of the previous session"). Before an index's launch date it has no members (None): a list that did not
exist in real time is never used.
"""
from __future__ import annotations

import bisect
import json
from pathlib import Path

ENGINE = Path(__file__).resolve().parent
HISTORY = ENGINE / "config" / "index_membership_history.json"
NIFTY500_TODAY = ENGINE / "config" / "universe" / "lists_2026-12-07" / "ind_nifty500list.csv"
QUALITY_SNAPSHOT = ENGINE / "config" / "quality_lists" / "2026-12-08"
SNAPSHOT_FILES = {
    "nifty500_quality50": "ind_nifty500Quality50_list.csv",
    "nifty200_quality30": "ind_nifty200Quality30_list.csv",
    "midcap150_quality50": "ind_niftymidcap150quality50list.csv",
    "smallcap250_quality50": "ind_niftySmallcap250_Quality50_list.csv",
    "nifty200": "ind_nifty200list.csv",
    "midcap150": "ind_niftymidcap150list.csv",
    "smallcap250": "ind_niftysmallcap250list.csv",
}
INDEX_KEYS = ("nifty500", "nifty200", "midcap150", "smallcap250",
              "nifty500_quality50", "nifty200_quality30", "midcap150_quality50", "smallcap250_quality50")
EXPECTED_SIZE = {"nifty500": 500, "nifty200": 200, "midcap150": 150, "smallcap250": 250,
                 "nifty500_quality50": 50, "nifty200_quality30": 30, "midcap150_quality50": 50,
                 "smallcap250_quality50": 50}


def load_history(path: Path | None = None) -> dict:
    return json.loads(Path(path or HISTORY).read_text(encoding="utf-8"))


def current_sets(nifty500_csv: Path | None = None, snapshot_dir: Path | None = None) -> tuple[dict, str]:
    """Today's official lists -> ({index_key: set(symbols)}, as-of date of the newest list)."""
    from universe import constituents
    out = {"nifty500": {r["symbol"] for r in constituents.parse(Path(nifty500_csv or NIFTY500_TODAY).read_bytes())}}
    snap = Path(snapshot_dir or QUALITY_SNAPSHOT)
    for key, f in SNAPSHOT_FILES.items():
        out[key] = {r["symbol"] for r in constituents.parse((snap / f).read_bytes())}
    man = json.loads((snap / "manifest.json").read_text(encoding="utf-8"))
    return out, man.get("snapshot_date") or snap.name


class Membership:
    """{index: [(effective_date, frozenset)]} rebuilt backwards; members(index, date) -> frozenset | None."""

    def __init__(self, history: dict, current: dict[str, set], asof: str):
        self.history, self.asof = history, asof
        self.renames = {k: v["to"] for k, v in (history.get("renames") or {}).items()}
        self.launch = {k: v["date"] for k, v in (history.get("launches") or {}).items()}
        self.coverage_from = (history.get("coverage") or {}).get("from")
        self.events = sorted((e for e in history["events"] if e["index"] in INDEX_KEYS),
                             key=lambda e: (e["effective_date"], e["id"]))
        if any(e["effective_date"] > asof for e in self.events):
            raise ValueError("a change is dated after today's lists: rebuild needs a newer snapshot")
        self.today = {k: frozenset(self.canon(s) for s in v) for k, v in current.items()}
        self.anomalies: list[dict] = []
        self.timeline: dict[str, list[tuple[str, frozenset]]] = {}
        for idx in INDEX_KEYS:
            state = set(self.today[idx])
            for e in reversed([x for x in self.events if x["index"] == idx]):
                inc = [self.canon(s) for s in e["included"]]
                exc = [self.canon(s) for s in e["excluded"]]
                bad_in = [s for s in inc if s not in state]
                bad_ex = [s for s in exc if s in state]
                if bad_in or bad_ex:
                    self.anomalies.append({"event": e["id"], "index": idx, "effective_date": e["effective_date"],
                                           "included_but_not_member_after": bad_in,
                                           "excluded_but_still_member_after": bad_ex,
                                           "source_url": e.get("source_url")})
                state = (state - set(inc)) | set(exc)
            self.timeline[idx] = self._ascending(idx)

    def canon(self, sym: str) -> str:
        return self.renames.get(sym, sym)

    def _ascending(self, idx) -> list[tuple[str, frozenset]]:
        """States in force, oldest first: [("0000-00-00", oldest), (E1, after change 1), ...]."""
        evs = [x for x in self.events if x["index"] == idx]
        state = set(self.today[idx])
        after = []
        for e in reversed(evs):
            after.append((e["effective_date"], frozenset(state)))
            state = (state - {self.canon(s) for s in e["included"]}) | {self.canon(s) for s in e["excluded"]}
        out = [("0000-00-00", frozenset(state))] + list(reversed(after))
        # merge same-date changes: keep the last state for a date
        merged: list[tuple[str, frozenset]] = []
        for d, s in out:
            if merged and merged[-1][0] == d:
                merged[-1] = (d, s)
            else:
                merged.append((d, s))
        return merged

    def members(self, idx: str, day: str) -> frozenset | None:
        """Members in force on `day` (ISO date). None before the index's launch date."""
        if idx in self.launch and day < self.launch[idx]:
            return None
        tl = self.timeline[idx]
        i = bisect.bisect_right([d for d, _ in tl], day) - 1
        return tl[max(i, 0)][1]

    def last_change_on_or_before(self, day: str, keys=INDEX_KEYS) -> str | None:
        """Effective date of the newest change (or launch) in force on `day` for these indices."""
        dates = [e["effective_date"] for e in self.events if e["index"] in keys and e["effective_date"] <= day]
        dates += [d for k, d in self.launch.items() if k in keys and d <= day]
        return max(dates) if dates else None

    def forward_replay(self) -> dict[str, frozenset]:
        """Oldest rebuilt state + every change in date order -> must equal today's lists."""
        out = {}
        for idx in INDEX_KEYS:
            state = set(self.timeline[idx][0][1])
            for e in (x for x in self.events if x["index"] == idx):
                state = (state - {self.canon(s) for s in e["excluded"]}) | {self.canon(s) for s in e["included"]}
            out[idx] = frozenset(state)
        return out

    def sizes(self) -> dict[str, list[tuple[str, int]]]:
        return {idx: [(d, len(s)) for d, s in self.timeline[idx]] for idx in INDEX_KEYS}

    def ever_members(self, idx: str, start: str, end: str) -> dict[str, list[list[str]]]:
        """{symbol: [[from, to], ...]} for every member at some point in [start, end]. `from` = first day in
        force (or `start`), `to` = first day it is no longer a member ('' = still a member on `end`)."""
        tl = self.timeline[idx]
        spans: dict[str, list[list[str]]] = {}
        for i, (d, s) in enumerate(tl):
            nxt = tl[i + 1][0] if i + 1 < len(tl) else None
            if (nxt is not None and nxt <= start) or d > end:
                continue
            lo = max(d, start)
            for sym in s:
                cur = spans.setdefault(sym, [])
                if cur and cur[-1][1] == lo:
                    cur[-1][1] = ""          # contiguous: extend
                elif not cur or cur[-1][1] != "":
                    cur.append([lo, ""])
            if nxt is not None and nxt <= end:
                for sym in s:
                    if sym not in tl[i + 1][1]:
                        spans[sym][-1][1] = nxt
                    else:
                        spans[sym][-1][1] = ""
        return spans


def price_coverage(m: Membership, idx: str, days, have: dict, past: set | None = None,
                   listed: dict | None = None) -> dict:
    """Member-days of `idx` over `days` (store sessions) split by whether the backtest has prices for the member
    on that day (`have`: {symbol: (first bar date, last bar date)}; a day inside that span counts as priced, a
    single missing bar inside it is a source gap, not survivorship). `past`: symbols priced from market-data
    past_members/ (W4), counted separately so the report shows how much of the survivorship gap they close.
    -> {member_days, member_days_with_prices, member_days_without_prices,
        member_days_with_prices_from_past_members, symbols_without_prices: {symbol: member-days}}"""
    past = past or set()
    listed = listed or {}
    tot = with_p = from_past = pre = 0
    missing: dict[str, int] = {}
    for d in days:
        mem = m.members(idx, d) or frozenset()
        if listed:   # batch B2: rows before a proven listing date (universe/membership_check.clip) are not members
            kept = frozenset(s for s in mem if not (s in listed and d < listed[s]))
            pre += len(mem) - len(kept)
            mem = kept
        tot += len(mem)
        for s in mem:
            span = have.get(s)
            if span and span[0] <= d <= span[1]:
                with_p += 1
                if s in past:
                    from_past += 1
            else:
                missing[s] = missing.get(s, 0) + 1
    return {"member_days": tot, "member_days_with_prices": with_p, "member_days_without_prices": tot - with_p,
            "member_days_with_prices_from_past_members": from_past, "pre_listing_member_days": pre,
            "symbols_without_prices": dict(sorted(missing.items()))}


def build(history_path: Path | None = None) -> Membership:
    cur, asof = current_sets()
    return Membership(load_history(history_path), cur, asof)


if __name__ == "__main__":  # pragma: no cover - quick human check
    import sys
    sys.path.insert(0, str(ENGINE))
    m = build()
    print(json.dumps({"anomalies": m.anomalies,
                      "sizes": {k: v[:3] + v[-2:] for k, v in m.sizes().items()},
                      "forward_replay_matches_today": all(m.forward_replay()[k] == m.today[k] for k in INDEX_KEYS)},
                     indent=1))
