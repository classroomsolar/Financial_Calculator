"""De-duplicate Business Standard / Financial Express RSS items. Standard library only.

Input items: dicts with keys title, link, source, published_ist (ISO 8601 with +05:30).
Output: list of clusters {head: item, duplicates: [items]} ordered by head time (newest first).
Stores no article body - only title, link, source, time.
"""
from __future__ import annotations

import datetime as dt
import re
import urllib.parse

TRACKING_PREFIXES = ("utm_", "fbclid", "gclid", "ref", "src", "cmpid", "ito")
STOPWORDS = frozenset("a an the of to in on for and or by with at from as is are be its it this "
                      "that after over amid says said".split())


def canonical_url(url: str) -> str:
    p = urllib.parse.urlsplit((url or "").strip())
    host = p.netloc.lower().removeprefix("www.").removeprefix("m.")
    path = re.sub(r"/amp/?$", "", p.path.rstrip("/")) or "/"
    path = path.replace("/amp/", "/")
    query = [(k, v) for k, v in urllib.parse.parse_qsl(p.query)
             if not k.lower().startswith(TRACKING_PREFIXES)]
    return urllib.parse.urlunsplit(("https", host, path, urllib.parse.urlencode(query), ""))


def _shingles(title: str, n: int = 2):
    words = [w for w in re.findall(r"[a-z0-9]+", (title or "").lower()) if w not in STOPWORDS]
    if len(words) < n:
        return set(words)
    return {" ".join(words[i:i + n]) for i in range(len(words) - n + 1)}


def _j(sa, sb):
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def jaccard(a: str, b: str) -> float:
    """Mean of word (unigram) and word-pair (bigram) Jaccard.

    Unigrams catch reordered rewrites ("Sensex, Nifty..." vs "Nifty, Sensex...");
    bigrams stop opposite headlines ("Sensex falls 500" vs "Sensex rises 500") merging.
    """
    return (_j(_shingles(a, 1), _shingles(b, 1)) + _j(_shingles(a, 2), _shingles(b, 2))) / 2


def _time(item):
    t = dt.datetime.fromisoformat(item["published_ist"])
    if t.tzinfo is None:
        raise ValueError("published_ist must carry a timezone: " + item["published_ist"])
    return t


def dedupe(items, *, threshold=0.6, window_hours=36):
    """Cluster by identical canonical URL, else by title similarity inside the time window."""
    ordered = sorted(items, key=_time)
    clusters = []
    for it in ordered:
        url = canonical_url(it.get("link", ""))
        t = _time(it)
        home = None
        for c in clusters:
            head = c["head"]
            if url == c["canonical_url"]:
                home = c
                break
            # audit #2 D1: "HDFC Bank faces RBI penalty" and "ICICI Bank faces RBI penalty" are two stories
            named = {x["symbol"] for x in [head, it, *c["duplicates"]] if x.get("symbol")}
            if len(named) <= 1 and abs((t - _time(head)).total_seconds()) <= window_hours * 3600 and \
                    jaccard(it.get("title", ""), head.get("title", "")) >= threshold:
                home = c
                break
        if home is None:
            clusters.append({"head": it, "canonical_url": url, "duplicates": []})
        else:
            home["duplicates"].append(it)
    for c in clusters:
        c["sources"] = sorted({c["head"].get("source")} |
                              {d.get("source") for d in c["duplicates"]})
    return sorted(clusters, key=lambda c: _time(c["head"]), reverse=True)
