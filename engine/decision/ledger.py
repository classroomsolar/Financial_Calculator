"""Append-only paper ledger of the MODEL portfolio (AD17: borrowed from ai-hedge-fund; D20-D24).

It records what the model would have done, never what Sir owns. It lives on the data branch
`paper-ledger` (file ledger.jsonl) and is public research. Who writes it (Sir, 9 Dec 2026): the EVENING run
(after the market_data job, on that day's close) records buys, sells and trims; the MORNING run (~10:30 IST,
market hours) records only red-flag exits (D22c); both may record fills of earlier orders; the weekly job records
nothing here. Every order fills at the next NSE open after it was recorded (pipeline.orders_to_record): never at
an open that had already passed (S9), which is the backtest's T+1 open (D24) for an on-time evening run.

File format: one JSON object per line, hash-chained so an edited or deleted line is detected:
  {"seq": n, "prev": sha of line n-1 ("" for the first), "event": ..., ..., "sha": sha256(prev + body)}
  body = the canonical JSON of the line without "sha".
Events
  ORDER   {order_id, side BUY|SELL|TRIM, symbol, rule, reason, signal_date, execute_date,
           value_inr (BUY: 5% of model value at the signal close), fraction (SELL 1.0, TRIM share to sell),
           sector, recorded_ist (when the run recorded it; execute_date's 09:15 open is after it),
           recorded_by (evening | morning)}   (orders written before 9 Dec 2026 have no recorded_* fields)
  FILL    {order_id, symbol, side, date, raw_open, adj_open, value_inr (BUY invested / SELL+TRIM proceeds),
           cost_inr, fraction; an exit whose cost used an out-of-date constant also carries cost_status OUT_OF_DATE
           and cost_note (AUD-B-08)}
  CANCEL  {order_id, symbol, reason}
Nothing is ever rewritten; append() refuses when the file on disk no longer matches what was loaded, and writes
the longer file through a temporary file + os.replace, so a crash cannot leave half a line (audit 9 Dec 2026,
CODE-08).

Anchor (CODE-08): the hash chain alone cannot see lines deleted from the END of the file, or a whole file written
again with fresh hashes. Every persisted run therefore also writes `ledger_anchor.json` next to the ledger
({events, head_sha, ...}; the same two values go into latest.json pipeline_status.sources.paper_ledger and into
the branch's commit message). On load, a ledger that is shorter than the anchor, or whose line number `events`
has another hash, is refused (LedgerError -> LEDGER_INVALID: no actions, no new buys). A longer ledger is fine
(the anchor is written after the append). No anchor file = first run: accepted. The anchor's `runs` list (newest
60) records which run mode persisted on which close; the morning run uses it to see a missed evening run (CODE-07).

A folder holding SYNTHETIC_MARK was written by `run_daily.py --dry-run` (made-up orders): a real run refuses it.
Value model: a position is tracked in rupees at its entry open, valued by the ratio of ADJUSTED prices
(current adj file), so a later split/bonus never changes its value (both prices scale by the same factor).
No quantities or holdings keys appear in latest.json (validator FORBIDDEN_KEYS).
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

FILE = "ledger.jsonl"
ANCHOR = "ledger_anchor.json"
SYNTHETIC_MARK = "SYNTHETIC_DRY_RUN_ONLY.txt"
SIDES = ("BUY", "SELL", "TRIM")
ANCHOR_RUNS_KEPT = 60
NOT_USED = ("the ledger is not used today: no model-portfolio actions (sells and trims included) and no new buys "
            "until it is repaired")


class LedgerError(Exception):
    """The ledger file is broken (bad JSON, broken hash chain, or changed under us)."""


def _canon(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def _sha(prev: str, body: dict) -> str:
    return hashlib.sha256((prev + _canon(body)).encode("utf-8")).hexdigest()


def grouped(sha: str) -> str:
    """A hash for latest.json: 4 characters, a hyphen, 4 characters ... The public file's privacy check refuses
    any run of 9 or more digits (account-number pattern), which a plain 64-character hex hash often contains."""
    return "-".join(sha[i:i + 4] for i in range(0, len(sha), 4))


def load_anchor(folder) -> dict | None:
    """ledger_anchor.json of a paper-ledger folder -> dict, or None when there is none. Unreadable -> LedgerError."""
    p = Path(folder) / ANCHOR
    if not p.exists():
        return None
    try:
        a = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(a, dict) or isinstance(a.get("events"), bool) or not isinstance(a.get("events"), int) \
                or a["events"] < 0 or not isinstance(a.get("head_sha"), str):
            raise ValueError("events / head_sha missing or of the wrong type")
    except (OSError, ValueError) as e:
        raise LedgerError(f"{ANCHOR} unreadable ({type(e).__name__}: {str(e)[:60]}); {NOT_USED}") from e
    return a


def evening_recorded(anchor: dict | None, asof: str) -> bool:
    """True when the anchor's run list shows a persisted EVENING run on the close `asof`."""
    return any(isinstance(r, dict) and r.get("mode") == "evening" and r.get("data_asof") == asof
               for r in (anchor or {}).get("runs") or [])


class Ledger:
    def __init__(self, folder, allow_synthetic: bool = False):
        self.folder = Path(folder)
        self.path = self.folder / FILE
        self.events: list[dict] = []
        self._raw = b""
        if not allow_synthetic and (self.folder / SYNTHETIC_MARK).exists():
            raise LedgerError(f"this folder holds SYNTHETIC dry-run orders ({SYNTHETIC_MARK}); a real run never "
                              f"reads them; {NOT_USED}")
        if self.path.exists():
            self._raw = self.path.read_bytes()
            self.events = self._parse(self._raw)
        self.anchor = load_anchor(self.folder)
        self._check_anchor()

    @staticmethod
    def _parse(raw: bytes) -> list[dict]:
        out, prev = [], ""
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError as e:
            raise LedgerError(f"{FILE} is not UTF-8 text ({str(e)[:60]}); {NOT_USED}") from e
        lines = text.splitlines()
        for i, line in enumerate(lines, start=1):
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
                if not isinstance(rec, dict):
                    raise json.JSONDecodeError("not an object", line, 0)
            except json.JSONDecodeError as e:
                half = (" - the LAST line is cut off (an append that crashed half-way?)"
                        if i == len(lines) and not text.endswith("\n") else "")
                raise LedgerError(f"line {i}: not JSON ({str(e)[:50]}){half}; {NOT_USED}") from e
            body = {k: v for k, v in rec.items() if k != "sha"}
            if rec.get("seq") != len(out) + 1 or rec.get("prev") != prev or rec.get("sha") != _sha(prev, body):
                raise LedgerError(f"line {i}: hash chain broken (edited, deleted or reordered line); {NOT_USED}")
            out.append(rec)
            prev = rec["sha"]
        return out

    def _check_anchor(self) -> None:
        a = self.anchor
        if a is None:
            return                                  # first run: nothing to compare with
        n, sha = a["events"], a["head_sha"]
        if len(self.events) < n:
            raise LedgerError(f"the ledger has {len(self.events)} event(s) but the previous run's anchor recorded "
                              f"{n}: lines were deleted from the end; {NOT_USED}")
        if (self.events[n - 1]["sha"] if n else "") != sha:
            raise LedgerError(f"event {n} does not have the hash the previous run's anchor recorded: the ledger "
                              f"was written again; {NOT_USED}")

    def anchor_after(self, new_events: list[dict]) -> dict:
        """{events, head_sha} of the ledger once new_events (not yet chained) are appended."""
        recs = self.make(new_events)
        return {"events": len(self.events) + len(recs), "head_sha": recs[-1]["sha"] if recs else self.last_sha}

    @property
    def last_sha(self) -> str:
        return self.events[-1]["sha"] if self.events else ""

    def make(self, events: list[dict]) -> list[dict]:
        """Chain new events after the loaded ones (not written)."""
        out, prev, seq = [], self.last_sha, len(self.events)
        for ev in events:
            seq += 1
            body = {"seq": seq, "prev": prev, **{k: v for k, v in ev.items() if k not in ("seq", "prev", "sha")}}
            rec = {**body, "sha": _sha(prev, body)}
            out.append(rec)
            prev = rec["sha"]
        return out

    def append(self, events: list[dict]) -> list[dict]:
        if not events:
            return []
        on_disk = self.path.read_bytes() if self.path.exists() else b""
        if on_disk != self._raw:
            raise LedgerError("ledger file changed since it was loaded; nothing appended")
        recs = self.make(events)
        self.folder.mkdir(parents=True, exist_ok=True)
        data = "".join(_canon(r) + "\n" for r in recs).encode("utf-8")
        # the longer file is written next to the ledger and swapped in: a crash leaves the old file, never half a line
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        with open(tmp, "wb") as fh:
            fh.write(on_disk + data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, self.path)
        self._raw = on_disk + data
        self.events += recs
        return recs

    # ---------- queries ----------
    def orders(self) -> list[dict]:
        return [e for e in self.events if e["event"] == "ORDER"]

    def has_order(self, order_id: str) -> bool:
        return any(e["event"] == "ORDER" and e["order_id"] == order_id for e in self.events)

    def signal_dates(self) -> set[str]:
        return {e["signal_date"] for e in self.orders()}


def order_id(signal_date: str, side: str, symbol: str) -> str:
    return f"{signal_date}:{side}:{symbol}"


def replay(events: list[dict], start_value: float) -> dict:
    """Events (persisted + in-memory) -> state.

    positions {symbol: {entry_date, entry_adj_open_at_fill, invested_inr, fraction, order_id, sector}}
    pending   [ORDER without FILL/CANCEL]   cash   closed [...]"""
    fills = {e["order_id"]: e for e in events if e["event"] == "FILL"}
    cancels = {e["order_id"]: e for e in events if e["event"] == "CANCEL"}
    cash, positions, pending, closed = float(start_value), {}, [], []
    seq = sorted(events, key=lambda e: (e.get("date") or e.get("execute_date") or "", e.get("seq") or 0))
    for ev in seq:
        if ev["event"] != "FILL":
            continue
        sym, side = ev["symbol"], ev["side"]
        if side == "BUY":
            cash -= ev["value_inr"] + ev["cost_inr"]
            positions[sym] = {"entry_date": ev["date"], "invested_inr": ev["value_inr"], "fraction": 1.0,
                              "order_id": ev["order_id"], "raw_open": ev["raw_open"],
                              "sector": ev.get("sector")}
        else:
            cash += ev["value_inr"] - ev["cost_inr"]
            p = positions.get(sym)
            if p is None:
                continue
            p["fraction"] = round(p["fraction"] * (1.0 - ev["fraction"]), 12)
            if side == "SELL" or p["fraction"] <= 1e-9:
                closed.append({**p, "symbol": sym, "exit_date": ev["date"]})
                positions.pop(sym)
    for o in (e for e in events if e["event"] == "ORDER"):
        if o["order_id"] not in fills and o["order_id"] not in cancels:
            pending.append(o)
    return {"cash": cash, "positions": positions, "pending": pending, "closed": closed}
