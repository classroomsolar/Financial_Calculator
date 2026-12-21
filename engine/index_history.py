"""Point-in-time index membership rebuilt from NSE Indices press releases (Step 4). Standard library only.

Plain words: niftyindices.com publishes only TODAY's member lists, but every change (a semi-annual review
or an interim replacement) is announced in a dated press release. Starting from today's official lists we
undo each change, newest first: the list just BEFORE a change = the list after it, minus the stocks it
included, plus the stocks it excluded. That gives who was a member on every past date, without ever using
today's membership for a past date.

Inputs
  engine/config/index_membership_history.json        releases (source URL, effective date, excluded/included),
                                                       renames, index launch dates, inferred gaps (VERIFY)
  engine/config/universe/lists_<date>/ind_nifty500list.csv          the newest reviewed Nifty 500 (exact bytes)
  engine/config/quality_lists/<date>/                               the newest reviewed 4 quality lists + 3 parents
  03-4: a newer folder is used only when the history file explains every change since each older folder (else the
  rebuild would put today's members into the past); the lists are STALE from the first quarter-end review after them.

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
UNIVERSE_ROOT = ENGINE / "config" / "universe"
QUALITY_ROOT = ENGINE / "config" / "quality_lists"
REVIEW_MONTHS = (3, 6, 9, 12)     # every semi-annual review in the history took effect on the last session of one of them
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


def _syms(path: Path) -> set[str]:
    from universe import constituents
    return {r["symbol"] for r in constituents.parse(Path(path).read_bytes())}


def _undo(history: dict, idx: str, state: set[str], after: str, upto: str) -> set[str]:
    """The members of `idx` on `after`, from its members on `upto`: every change in between undone, newest first."""
    ren = {k: v["to"] for k, v in (history.get("renames") or {}).items()}
    c = lambda names: {ren.get(s, s) for s in names}  # noqa: E731
    state = c(state)
    for e in sorted((e for e in history["events"] if e["index"] == idx and after < e["effective_date"] <= upto),
                    key=lambda e: (e["effective_date"], e["id"]), reverse=True):
        state = (state - c(e["included"])) | c(e["excluded"])
    return state


def newest_explained(history: dict, folders: list[tuple[str, dict[str, set]]]) -> int:
    """03-4: position of the newest list folder whose lists, with the history's changes undone, equal every older folder's.
    folders: [(date, {index: symbols})] oldest first. A folder the history does not explain (its press release is not in
    the file yet) is passed over: used, it would put today's members into the past."""
    for n in range(len(folders) - 1, 0, -1):
        date, sets = folders[n]
        if all(_undo(history, idx, sets[idx], d0, date) == _undo(history, idx, old[idx], d0, d0)
               for d0, old in folders[:n] for idx in sets):
            return n
    return 0


def _folders(universe_root: Path, quality_root: Path) -> tuple[list, list]:
    n5 = [(p.parent.name[len("lists_"):], p) for p in sorted(Path(universe_root).glob("lists_????-??-??/ind_nifty500list.csv"))]
    ql = [(d.name, d) for d in sorted(Path(quality_root).glob("????-??-??"))
          if (d / "manifest.json").exists() and all((d / f).exists() for f in SNAPSHOT_FILES.values())]
    return n5, ql


def list_paths(history: dict | None = None, universe_root: Path = UNIVERSE_ROOT,
               quality_root: Path = QUALITY_ROOT) -> tuple[Path, Path]:
    """(Nifty 500 csv, quality snapshot folder) in use: the newest reviewed ones the history explains."""
    history = history or load_history()
    n5, ql = _folders(universe_root, quality_root)
    i = newest_explained(history, [(d, {"nifty500": _syms(p)}) for d, p in n5])
    j = newest_explained(history, [(d, {k: _syms(p / f) for k, f in SNAPSHOT_FILES.items()}) for d, p in ql])
    return n5[i][1], ql[j][1]


NIFTY500_TODAY, QUALITY_SNAPSHOT = list_paths()


def current_sets(nifty500_csv: Path | None = None, snapshot_dir: Path | None = None) -> tuple[dict, str]:
    """The lists in use -> ({index_key: set(symbols)}, as-of date: the day BOTH lists are proven for)."""
    n5, snap = Path(nifty500_csv or NIFTY500_TODAY), Path(snapshot_dir or QUALITY_SNAPSHOT)
    out = {"nifty500": _syms(n5), **{key: _syms(snap / f) for key, f in SNAPSHOT_FILES.items()}}
    man = json.loads((snap / "manifest.json").read_text(encoding="utf-8"))
    asof = man.get("snapshot_date") or snap.name
    return out, min(asof, n5.parent.name[len("lists_"):]) if n5.parent.name.startswith("lists_") else asof


def list_dates() -> dict[str, str]:
    """{index: date of the list in use} - the Nifty 500 folder and the quality snapshot are dated apart."""
    return {"nifty500": NIFTY500_TODAY.parent.name[len("lists_"):], **{k: QUALITY_SNAPSHOT.name for k in SNAPSHOT_FILES}}


def next_review(asof: str) -> str:
    """The first semi-annual review after `asof`: the last NSE session of the next March / June / September / December
    (engine/config/nse_holidays.json; a year without a list: the last weekday)."""
    from decision import calendar as cal, prices
    hol, ym = cal.load_holidays(), asof[:7]
    while True:
        if int(ym[5:7]) in REVIEW_MONTHS and prices._last_session(ym, hol) > asof:
            return prices._last_session(ym, hol)
        ym = prices._month_add(ym, 1)


def stale_flag(asof: str | None, end: str) -> str | None:
    """03-4: 'MEMBERSHIP_STALE:<asof>' when a run that ends on `end` judges sessions on or after that review with lists
    from before it; None while the lists are current (or the run brought its own membership without a date)."""
    return f"MEMBERSHIP_STALE:{asof}" if asof and end >= next_review(asof) else None


class Membership:
    """{index: [(effective_date, frozenset)]} rebuilt backwards; members(index, date) -> frozenset | None."""

    def __init__(self, history: dict, current: dict[str, set], asof: str, dates: dict[str, str] | None = None):
        """asof: the day all lists are proven for; dates: {index: its own list's date} when they differ (03-4)."""
        self.history, self.asof = history, asof
        self.renames = {k: v["to"] for k, v in (history.get("renames") or {}).items()}
        self.launch = {k: v["date"] for k, v in (history.get("launches") or {}).items()}
        self.coverage_from = (history.get("coverage") or {}).get("from")
        self.events = sorted((e for e in history["events"] if e["index"] in INDEX_KEYS),
                             key=lambda e: (e["effective_date"], e["id"]))
        if any(e["effective_date"] > (dates or {}).get(e["index"], asof) for e in self.events):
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
                   listed: dict | None = None, bars: dict | None = None) -> dict:
    """Member-days of `idx` over `days` (store sessions) split by whether the backtest has prices for the member
    on that day (`have`: {symbol: (first bar date, last bar date)}; a day inside that span counts as priced, a
    single missing bar inside it is a source gap, not survivorship). `past`: symbols priced from market-data
    past_members/ (W4), counted separately so the report shows how much of the survivorship gap they close.
    bars (03-7): {symbol: collection of its bar dates} -> also `without_a_bar`: every member-day with no bar ON that
    day (the days outside the span AND the holes inside it), in total and per year.
    -> {member_days, member_days_with_prices, member_days_without_prices,
        member_days_with_prices_from_past_members, symbols_without_prices: {symbol: member-days}}"""
    past = past or set()
    listed = listed or {}
    tot = with_p = from_past = pre = 0
    missing: dict[str, int] = {}
    years: dict[str, list[int]] = {}
    for d in days:
        mem = m.members(idx, d) or frozenset()
        if listed:   # batch B2: rows before a proven listing date (universe/membership_check.clip) are not members
            kept = frozenset(s for s in mem if not (s in listed and d < listed[s]))
            pre += len(mem) - len(kept)
            mem = kept
        tot += len(mem)
        if bars is not None:
            y = years.setdefault(d[:4], [0, 0])
            y[0] += len(mem)
            y[1] += sum(1 for s in mem if d not in (bars.get(s) or ()))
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
            "symbols_without_prices": dict(sorted(missing.items())),
            **({} if bars is None else {"without_a_bar": {
                "member_days": sum(b for _, b in years.values()),
                "share": round(sum(b for _, b in years.values()) / tot, 6) if tot else None,
                "share_by_year": {y: round(b / a, 6) for y, (a, b) in sorted(years.items()) if a}}})}


def build(history_path: Path | None = None) -> Membership:
    cur, asof = current_sets()
    return Membership(load_history(history_path), cur, asof, list_dates())


if __name__ == "__main__":  # pragma: no cover - quick human check
    import sys
    sys.path.insert(0, str(ENGINE))
    m = build()
    print(json.dumps({"anomalies": m.anomalies,
                      "sizes": {k: v[:3] + v[-2:] for k, v in m.sizes().items()},
                      "forward_replay_matches_today": all(m.forward_replay()[k] == m.today[k] for k in INDEX_KEYS)},
                     indent=1))
