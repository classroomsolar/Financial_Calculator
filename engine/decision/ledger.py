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
           cost_inr, fraction}
  CANCEL  {order_id, symbol, reason}
Nothing is ever rewritten; append() refuses when the file on disk no longer matches what was loaded.
Value model: a position is tracked in rupees at its entry open, valued by the ratio of ADJUSTED prices
(current adj file), so a later split/bonus never changes its value (both prices scale by the same factor).
No quantities or holdings keys appear in latest.json (validator FORBIDDEN_KEYS).
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

FILE = "ledger.jsonl"
SIDES = ("BUY", "SELL", "TRIM")


class LedgerError(Exception):
    """The ledger file is broken (bad JSON, broken hash chain, or changed under us)."""


def _canon(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def _sha(prev: str, body: dict) -> str:
    return hashlib.sha256((prev + _canon(body)).encode("utf-8")).hexdigest()


class Ledger:
    def __init__(self, folder):
        self.folder = Path(folder)
        self.path = self.folder / FILE
        self.events: list[dict] = []
        self._raw = b""
        if self.path.exists():
            self._raw = self.path.read_bytes()
            self.events = self._parse(self._raw)

    @staticmethod
    def _parse(raw: bytes) -> list[dict]:
        out, prev = [], ""
        for i, line in enumerate(raw.decode("utf-8").splitlines(), start=1):
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError as e:
                raise LedgerError(f"line {i}: not JSON ({e})") from e
            body = {k: v for k, v in rec.items() if k != "sha"}
            if rec.get("seq") != len(out) + 1 or rec.get("prev") != prev or rec.get("sha") != _sha(prev, body):
                raise LedgerError(f"line {i}: hash chain broken (edited, deleted or reordered line)")
            out.append(rec)
            prev = rec["sha"]
        return out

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
        with open(self.path, "ab") as fh:
            fh.write(data)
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
