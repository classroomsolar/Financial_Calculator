"""The exponential moving average every part of the engine uses (multiplier 2/(n+1), first value = the simple average
of the first n values). The rest of the old v0.4 module was removed on 29 Dec 2026: nothing used it."""
from __future__ import annotations


def ema(v, n):
    if n < 1: raise ValueError("EMA n must be positive")
    out=[]; state=None; k=2/(n+1)
    for i,p in enumerate(v):
        if p is None:
            out.append(None); continue
        if state is None:
            prefix=[q for q in v[:i+1] if q is not None]
            if len(prefix)<n:
                out.append(None); continue
            state=sum(prefix[-n:])/n
        else:
            state=(p-state)*k+state
        out.append(state)
    return out
