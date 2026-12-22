"""Stored rupee levels -> today's price basis (audit 04-1 split / bonus, 04-2 dividend / rights).

algo/open_signals.json and algo/subledgers.json keep a stop, a target, an entry and closes as rupee prices of the day
they were written. The store re-bases the WHOLE adjusted series on a split or bonus (universe/store.adjust), so those
levels must be multiplied by the same factor before they are compared with today's close. The factor is taken from the
store itself: today's adjusted close of the stored date / the close stored for that date, and it must equal the product
of the split / bonus (and reviewed price-factor) events the store recorded after that date. Anything else -> (None, why):
the caller shows DATA and decides no stop or exit. Nothing here guesses a factor.

A dividend or rights ex-date does NOT re-base the store: the price falls by the payout. As in the model's stop-loss
(D22b, G158 / ST13-B2-6) every level set before the ex-date is multiplied by F = 1 - D / T-1 close (TERP / P for rights)
on that date; an amount NSE's text does not give pauses the exits for model.json cash_event_unread_watch_sessions
sessions."""
from __future__ import annotations

from decision import prices

# a smaller difference is a corrected close, not a corporate action (the smallest real bonus / split moves far more)
TOL = 0.005


def recorded(entry: dict | None, after: str) -> tuple[float, list[str]]:
    """(product of the factors, ex-dates) of the events the store applied with an ex-date after `after`."""
    ca = (entry or {}).get("corporate_actions") or {}
    f, dates = 1.0, []
    for e in list(ca.get("applied") or []) + list(ca.get("price_factors") or []):
        ex, k = str(e.get("exDate") or "")[:10], e.get("factor")
        if ex > after and isinstance(k, (int, float)) and not isinstance(k, bool) and k > 0:
            f *= float(k)
            dates.append(ex)
    return f, sorted(set(dates))


def factor(x, ref_date: str | None, ref_close) -> tuple[float | None, str]:
    """-> (k, text): multiply every level stored on `ref_date` (whose adjusted close was then `ref_close`) by k.
    k None = not known (text says why). ref_close None (an order written before the closes were kept): the recorded
    factors alone are used."""
    if x is None:
        return None, "no usable adjusted price series (prices or corporate actions not verified)"
    f, dates = recorded(x.entry, ref_date or "")
    txt = f"split / bonus ex-date {', '.join(dates)}: levels x {f:g}" if dates else ""
    if ref_close is None:
        return f, txt
    i = x.pos.get(ref_date)
    if i is None or not ref_close > 0:
        return None, f"no bar of {ref_date} to compare the stored levels with"
    k = x.c[i] / ref_close
    if abs(k - 1) <= TOL:                       # same basis (or already moved to it on an earlier evening)
        return 1.0, ""
    if dates and abs(k / f - 1) <= TOL:
        return f, txt
    return None, (f"the close of {ref_date} was stored as {ref_close:,.2f} and is now {x.c[i]:,.2f}: no recorded split "
                  "or bonus explains it")


def cash_between(x, after: str, upto: str) -> list[dict]:
    """The read dividend / rights events with an ex-date in (after, upto]: [{ex_date, kind, share, factor}]."""
    return [c for c in x.cash_events["read"] if after < c["ex_date"] <= upto]


def unread_cash(eng, x, since: str, day: str) -> str | None:
    """Ex-date of a payout whose amount NSE's text does not give, after `since` (the day the levels were set) and inside
    the last cash_event_unread_watch_sessions sessions up to `day`; None = nothing to wait for."""
    rows = [c["ex_date"] for c in x.cash_events["unread"] if since < c["ex_date"] <= day]
    if not rows:
        return None
    n = int(eng.d.model.get("cash_event_unread_watch_sessions", prices.CASH_EVENT_UNREAD_WATCH_SESSIONS_DEFAULT))
    k = eng.d.cal_pos.get(day)
    start = eng.d.calendar[max(0, k - n + 1)] if k is not None else since
    return next((ex for ex in reversed(sorted(rows)) if ex >= start), None)


def residual_between(x, after: str, upto: str) -> str | None:
    """The first date in (after, upto] whose price move nothing recorded explains, or None: a corporate-action date with a
    residual (store flag CA_RESIDUAL_ABOVE_12PCT, G034) or a jump without any listed event (UNEXPLAINED_MOVE, 07-2). No
    stop or exit is decided across it until it is reviewed."""
    return next((d for d in prices.residual_dates(x.entry) if after < d <= upto), None)


def residual_text(x, day: str) -> str:
    if day in prices.unexplained_dates(x.entry):
        return f"no listed split, bonus or demerger explains the price jump on {day} (under review)"
    return f"the price move on the corporate-action date {day} is not explained by the recorded factor (under review)"
