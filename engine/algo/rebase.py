"""Stored rupee levels -> today's price basis (audit 04-1).

algo/open_signals.json and algo/subledgers.json keep a stop, a target, an entry and closes as rupee prices of the day
they were written. The store re-bases the WHOLE adjusted series on a split or bonus (universe/store.adjust), so those
levels must be multiplied by the same factor before they are compared with today's close. The factor is taken from the
store itself: today's adjusted close of the stored date / the close stored for that date, and it must equal the product
of the split / bonus (and reviewed price-factor) events the store recorded after that date. Anything else -> (None, why):
the caller shows DATA and decides no stop or exit. Nothing here guesses a factor."""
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


def residual_between(x, after: str, upto: str) -> str | None:
    """The first ex-date in (after, upto] whose price move the recorded factor does not explain (store flag
    CA_RESIDUAL_ABOVE_12PCT, G034), or None: no stop or exit is decided across it until it is reviewed."""
    return next((d for d in prices.residual_dates(x.entry) if after < d <= upto), None)
