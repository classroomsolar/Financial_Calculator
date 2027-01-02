#!/usr/bin/env python3
"""The repeat work of every fix, done by GitHub at each push to a pull request (register D278; .github/workflows/old_new.yml).

Three comparisons of the code of `main` (old) with the code of the pull request (new). No AI, no clock, nothing is written back:
  tests   the new and changed tests are run on the OLD code: a test that proves a fault must fail there. Says how many do.
  flags   the red flags of every stored day are built with both codes from the same stored texts; every difference is named.
  lists   the list is built with both codes from the same stored data and the same clock, for the 500 and for all companies.
A difference is no error: the chat that made the change explains it. The step is red only when the NEW code cannot do its work.

Use: old_new.py tests|flags|lists --old <clone at main> --new <clone at the pull request> [--data <folder with the data branches>]
The clone of `main` gets the new tests put into it, so it is a throw-away one. The chat reads the result with .github/scripts/pr_report.py.
Only the standard library; `tests` needs pytest and pytest-xdist."""
from __future__ import annotations

import argparse
import ast
import datetime as dt
import json
import os
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from collections import Counter
from functools import lru_cache
from pathlib import Path

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
SHOWN = 30                                 # so many examples of one kind are named; the rest is counted
# What the tests need beside the code: their own folders and the vectors that both languages share
TEST_PATHS = ("engine/tests", "website/tests", "website/data/test_vectors.json")
# (name, companies, quality): the list that is live, and the one behind the two switches
LISTS = (("the 500", "nifty500", "nse_quality_lists"), ("all companies, own score", "all", "own_score"))
NO_MEANING = {"list_hash", "generated_at_ist", "published_ist_run"}      # differ whenever anything else does
KEYS = ("symbol", "type", "rule", "strategy", "id", "code", "scheme_code", "source_id", "sector", "paper", "link", "title", "date", "session", "name")


# ------------------------------------------------------------------------------------------------ the short report
def report(title: str, lines: list[str]) -> None:
    """One short text: in the log, on the page of the run, and as a note that `pr_report.py` reads."""
    text = "\n".join(lines)
    print(f"--- {title}\n{text}", flush=True)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(f"### {title}\n```\n{text}\n```\n")
    if os.environ.get("GITHUB_ACTIONS") == "true":
        print(f"::notice title={title}::" + text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A"), flush=True)


def some(names, n: int = SHOWN) -> str:
    names = list(names)
    return ", ".join(names[:n]) + (f" and {len(names) - n} more" if len(names) > n else "") if names else "none"


def git(tree, *args) -> str:
    return subprocess.run(["git", "-C", str(tree), *args], check=True, capture_output=True, text=True).stdout


def changed_files(old, new) -> list[str]:
    """Every file that differs between the two codes (a deleted one too)."""
    return git(new, "diff", "--name-only", git(old, "rev-parse", "HEAD").strip(), "HEAD").split()


def touches(files, *starts) -> bool:
    return any(f.startswith(starts) and not f.startswith("engine/tests/") for f in files)


# ------------------------------------------------------------------------------------------------ 1. the tests
def test_functions(text: str) -> dict[str, str]:
    """{node id inside the file: its code, with its decorators} of every test of a file."""
    out = {}

    def walk(body, before):
        for n in body:
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name.startswith("test"):
                out["::".join([*before, n.name])] = ast.dump(n)
            elif isinstance(n, ast.ClassDef) and n.name.startswith("Test"):
                walk(n.body, [*before, n.name])
    walk(ast.parse(text).body, [])
    return out


def new_tests(old, new, files) -> list[str]:
    """Node ids of the tests that are new or whose own code changed."""
    out = []
    for f in files:
        if not (f.startswith("engine/tests/test_") and f.endswith(".py") and (Path(new) / f).is_file()):
            continue
        before = Path(old) / f
        was = test_functions(before.read_text(encoding="utf-8")) if before.is_file() else {}
        out += [f"{f}::{k}" for k, code in test_functions((Path(new) / f).read_text(encoding="utf-8")).items() if was.get(k) != code]
    return out


def read_junit(path) -> dict[str, list[tuple[str, str]]]:
    """{test name without its parameters: [(result, first line of the error), ...]}"""
    out: dict = {}
    for case in ET.parse(path).getroot().iter("testcase"):
        state, why = "passed", ""
        for kind in ("failure", "error", "skipped"):
            hit = case.find(kind)
            if hit is not None:
                state, why = kind, (hit.get("message") or "").strip().split("\n")[0]
                break
        out.setdefault((case.get("name") or "").split("[")[0], []).append((state, why))
    return out


# the old code has no function, argument or field of that name: such a test cannot show that the old ANSWER was wrong
NOT_THERE = ("AttributeError", "ImportError", "ModuleNotFoundError", "TypeError", "NameError", "KeyError", "FileNotFoundError", "collection failure")


def sort_results(cases: dict) -> dict[str, list[str]]:
    got: dict = {"fails": [], "not_there": [], "passes": [], "skipped": []}
    for name, rows in sorted(cases.items()):
        bad = [(s, why) for s, why in rows if s in ("failure", "error")]
        if bad:
            only_missing = all(s == "error" or why.startswith(NOT_THERE) for s, why in bad)
            got["not_there" if only_missing else "fails"].append(name)
        else:
            got["skipped" if all(s == "skipped" for s, _ in rows) else "passes"].append(name)
    return got


def cmd_tests(a) -> int:
    files = changed_files(a.old, a.new)
    ids = new_tests(a.old, a.new, files)
    node = [f for f in files if f.startswith("website/tests/") and f.endswith(".mjs")]
    title = "New tests on the old code"
    if not ids and not node:
        report(title, ["No test is new or changed."])
        return 0
    git(a.old, "checkout", git(a.new, "rev-parse", "HEAD").strip(), "--", *TEST_PATHS)
    lines = []
    if ids:
        with tempfile.TemporaryDirectory() as td:
            xml = Path(td) / "r.xml"
            # --continue-on-collection-errors: one file that cannot be loaded there hides no other
            r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--continue-on-collection-errors",
                                *(["-n", str(a.workers), "--dist", "loadfile"] if a.workers > 1 else []), f"--junitxml={xml}", *ids], cwd=a.old, capture_output=True, text=True)
            if not xml.is_file():
                report(title, ["pytest gave no result on the old code:", *r.stdout.splitlines()[-8:], *r.stderr.splitlines()[-8:]])
                return 1
            cases = read_junit(xml)
            got = sort_results(cases)
            every = [s for rows in cases.values() for s, _ in rows]
        lines += [f"{len(ids)} tests ({len(every)} cases) are new or changed; {sum(s in ('failure', 'error') for s in every)} cases fail on the old code:",
                  f"  fail with a wrong answer: {len(got['fails'])} - {some(got['fails'])}",
                  f"  cannot run there (name, field or file is new, so the old answer was not seen): {len(got['not_there'])} - {some(got['not_there'])}",
                  f"  pass there too (they guard what must stay): {len(got['passes'])} - {some(got['passes'])}"]
        if got["skipped"]:
            lines.append(f"  skipped: {len(got['skipped'])} - {some(got['skipped'])}")
        if not got["fails"]:
            lines.append("  LOOK: no test shows a wrong answer of the old code.")
    if node:
        r = subprocess.run(["node", "--test", "--test-reporter=tap", *sorted(node)], cwd=a.old, capture_output=True, text=True)
        bad = [ln.split(" - ", 1)[1].strip() for ln in r.stdout.splitlines() if ln.lstrip().startswith("not ok") and " - " in ln]
        bad = [b for b in bad if not b.endswith(".mjs")]
        lines.append(f"Tests of the page ({some(node)}) on the old page: {len(bad)} fail - {some(bad)}")
    report(title, lines)
    return 0


# ------------------------------------------------------------------------------------------------ 2. red flags of every stored day
def _tree_path(tree) -> None:
    """Only the code of `tree` is imported: this file's own folder leaves the search path."""
    here = str(Path(__file__).resolve().parent)
    sys.path[:] = [str(Path(tree).resolve() / "engine")] + [p for p in sys.path if p not in ("", here)]


def headline_tag(title: str) -> tuple:
    """(company, event type) that the imported code gives a headline. A stored headline carries what the code of its own day
    gave it, so it is read again: otherwise a change of the rules would not show."""
    from news import feeds
    sym = _mapper().map(title)[0]
    return sym, feeds.redflag_type(title, sym)


@lru_cache(maxsize=1)
def _mapper():
    from news import feeds
    return feeds.HeadlineMapper.from_files()


_tag = lru_cache(maxsize=None)(headline_tag)


def build_flags(tree, data, now: dt.datetime) -> dict:
    """The red-flag document that the code of `tree` makes at `now` from the stored texts alone (no website is asked)."""
    from decision import newsfeed, redfeed
    from news import feeds
    cfg = redfeed.load_cfg(Path(tree) / "engine/config/redflag_sources.json")
    days = int(float(cfg.get("lookback_days", 30)))
    head = int(feeds.load_config().get("headline_redflag_lookback_days", 7))
    day = now.date().isoformat()

    def offline(*_a, **_k):
        raise OSError("stored texts only")
    heads = [{**d, "items": [{**i, **dict(zip(("symbol", "redflag_type"), _tag(i["title"])))} for i in d.get("items") or []]}
             for d in feeds.load_window(data / "news-feeds", day, head)]
    return redfeed.build(cfg, now=now, universe_csv=Path(tree) / "engine/config/universe/nifty500.csv", http=offline,
                         facts_docs=[d for _, d in newsfeed.load_window(data / "news-facts", day, days + 1)],
                         headline_items=feeds.redflag_items(heads),
                         filings_root=data / "filings-facts", archive_root=data / "redflag-archive")[0]


def stored_days(data) -> list[str]:
    out = set()
    for b in ("news-facts", "news-feeds", "filings-facts", "redflag-archive"):
        for p in (data / b).iterdir() if (data / b).is_dir() else []:
            try:
                out.add(dt.date.fromisoformat(p.name).isoformat())
            except ValueError:
                pass
    return sorted(out)


def flag_rows(doc: dict) -> dict:
    """{what: how it was judged} of one day: the flags, and what became of each text that gave none."""
    out = {("flag", r["symbol"], r["type"]): r["level"] for r in doc.get("items") or []}
    for part in ("unresolved", "newspaper_only", "newspaper_unresolved", "ignored"):
        for r in doc.get(part) or []:
            what = str(r.get("title") or r.get("summary") or r.get("company") or r.get("link") or "")[:160]
            out[(part, str(r.get("symbol") or r.get("company") or ""), what)] = str(r.get("reason") or r.get("type") or part).split(":")[0][:60]
    return out


def dump_flags(a) -> int:
    _tree_path(a.tree)
    out = {}
    for day in stored_days(a.data):
        doc = build_flags(a.tree, a.data, dt.datetime.fromisoformat(f"{day}T23:59:00+05:30"))
        out[day] = {"rows": [[*k, v] for k, v in flag_rows(doc).items()], "counts": doc["counts"]}
    titles = {i["title"] for f in (a.data / "news-feeds").glob("*/news_feeds_*.json") for i in json.loads(f.read_text(encoding="utf-8")).get("items") or []}
    out["headlines"] = {t: " ".join(x or "-" for x in _tag(t)) for t in sorted(titles)}
    a.out.write_text(json.dumps(out), encoding="utf-8")
    return 0


def compare_flags(old: dict, new: dict) -> list[str]:
    flags, texts, read = {}, {}, 0
    ho, hn = old.pop("headlines", {}), new.pop("headlines", {})
    heads = [f"  {t[:120]} | {ho.get(t)} -> {hn.get(t)}" for t in sorted({*ho, *hn}) if ho.get(t) != hn.get(t)]
    for day in sorted({*old, *new}):
        o = {tuple(r[:3]): r[3] for r in (old.get(day) or {}).get("rows", [])}
        n = {tuple(r[:3]): r[3] for r in (new.get(day) or {}).get("rows", [])}
        c = (new.get(day) or {}).get("counts") or {}
        read += sum(int(c.get(k) or 0) for k in ("official_items", "newspaper_facts", "filing_items", "headlines"))
        for k in sorted({*o, *n}):
            if o.get(k) != n.get(k):
                (flags if k[0] == "flag" else texts).setdefault((k, o.get(k), n.get(k)), []).append(day)
    lines = [f"{len(new)} stored days, {read} texts read over all days (a text counts on each day that looks back to it); {len(hn)} different headlines."]
    if not flags and not texts and not heads:
        return lines + ["No difference: same flags, same levels, same reasons, same company of every headline."]
    lines.append(f"Flags that differ: {len(flags)}")
    lines += [f"  {k[1]} {k[2]}: {o or 'no flag'} -> {n or 'no flag'} ({days[0]}{' to ' + days[-1] if len(days) > 1 else ''}, {len(days)} days)"
              for (k, o, n), days in list(flags.items())[:SHOWN]]
    lines += [f"  and {len(flags) - SHOWN} more"] if len(flags) > SHOWN else []
    lines.append(f"Headlines that get another company or event: {len(heads)}")
    lines += heads[:SHOWN] + ([f"  and {len(heads) - SHOWN} more"] if len(heads) > SHOWN else [])
    lines.append(f"Texts without a flag that are sorted in another way: {len(texts)}")
    lines += [f"  {k[2][:110]} | {k[0]} {o or '-'} -> {n or '-'}" for (k, o, n), _ in list(texts.items())[:SHOWN]]
    lines += [f"  and {len(texts) - SHOWN} more"] if len(texts) > SHOWN else []
    return lines


def both(a, sub: str, *more) -> tuple[dict | None, dict | None, str]:
    """This file's helper `sub` with each code, side by side -> (old, new, what went wrong)."""
    with tempfile.TemporaryDirectory() as td:
        runs = {}
        for who in ("old", "new"):
            out = Path(td) / f"{who}.json"
            runs[who] = (out, subprocess.Popen([sys.executable, str(Path(__file__).resolve()), sub, "--tree", str(getattr(a, who)), "--data", str(a.data), "--out", str(out), *more],
                                               cwd=getattr(a, who), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True))
        got = {}
        for who, (out, p) in runs.items():
            log = p.communicate()[0]
            ok = p.returncode == 0 and out.is_file()
            got[who] = json.loads(out.read_text(encoding="utf-8")) if ok else None
            got[who + "_log"] = "" if ok else f"exit {p.returncode}: " + " | ".join(log.strip().splitlines()[-4:])[:700]
        return got["old"], got["new"], got["old_log"] and f"old: {got['old_log']}" or got["new_log"] and f"new: {got['new_log']}" or ""


def cmd_flags(a) -> int:
    title = "Red flags of all stored days, old and new code"
    if not touches(changed_files(a.old, a.new), "engine/"):
        report(title, ["Nothing under engine/ changed."])
        return 0
    old, new, err = both(a, "dump-flags")
    if new is None or old is None:
        report(title, [f"Could not be compared. {err}"])
        return 1 if new is None else 0
    report(title, compare_flags(old, new))
    return 0


# ------------------------------------------------------------------------------------------------ 3. the list
def dump_list(a) -> int:
    """The evening list of the code of `tree` at the clock `--now`, from the stored data; its red flags from the stored texts."""
    _tree_path(a.tree)
    now = dt.datetime.fromisoformat(a.now)
    flags, d = a.out.with_suffix(".flags.json"), a.data
    from decision import redfeed
    doc = build_flags(a.tree, a.data, now)
    for s in doc["sources"].values():             # the stored texts stand for the official lists: nobody failed to answer here
        s.update(status="ok" if s.get("status") == "failed" else s.get("status"), error=None)
    redfeed.write(doc, flags)
    import run_daily
    return run_daily.main(["--mode", "evening", "--now", a.now, "--companies", a.companies, "--quality", a.quality, "--red-flags", str(flags), "--out", str(a.out),
                           "--store", str(d / "market-data"), "--store-all", str(d / "market-data-all"), "--news-facts", str(d / "news-facts"), "--news-feeds", str(d / "news-feeds"),
                           "--filings-facts", str(d / "filings-facts"), "--redflag-archive", str(d / "redflag-archive"), "--ledger", str(d / "paper-ledger")])


def flatten(x, path=()) -> dict:
    """{path: value}; the rows of a list are named by what they are about, so one new row does not move all others."""
    out = {}
    if isinstance(x, dict):
        for k, v in x.items():
            if k not in NO_MEANING:
                out.update(flatten(v, (*path, str(k))))
    elif isinstance(x, list) and x and all(isinstance(r, dict) for r in x):
        seen: Counter = Counter()
        for r in x:
            name = "/".join(str(r[k])[:60] for k in KEYS if isinstance(r.get(k), (str, int)))[:140] or "row"
            seen[name] += 1
            out.update(flatten(r, (*path, name if seen[name] == 1 else f"{name}#{seen[name]}")))
        out[(*path, "(order)")] = [str(r.get("symbol") or "") for r in x] if any(r.get("symbol") for r in x) else len(x)
    else:
        out[path] = x
    return out


def _by(rows, key="symbol") -> dict:
    return {r[key]: r for r in rows or [] if isinstance(r, dict) and r.get(key)}


def compare_lists(old: dict, new: dict) -> list[str]:
    """First what Jay reads (Buy, Watch, actions, ranks, flags), then every other field, counted by part of the file."""
    a, b = flatten(old), flatten(new)
    diff = [p for p in {**a, **b} if a.get(p, "-") != b.get(p, "-") or (p in a) != (p in b)]
    tl = lambda d, k: _by((d.get("todays_list") or {}).get(k))                                     # noqa: E731
    wo, wn = _by(old.get("watchlist")), _by(new.get("watchlist"))
    lines = [f"Close of {new.get('data_asof')}; {len(wn)} companies, {sum(1 for r in wn.values() if r.get('rank'))} ranked."]
    if not diff:
        return lines + ["No difference in any field of the list."]
    for k, word in (("buy", "Buy"), ("watch", "Watch")):
        o, n = tl(old, k), tl(new, k)
        lines.append(f"{word}: {len(o)} -> {len(n)}" + ("" if set(o) == set(n) else f"; new {some(sorted(set(n) - set(o)))}; gone {some(sorted(set(o) - set(n)))}"))
    act = [{(r.get("action"), r.get("symbol"), r.get("rule")) for r in d.get("actions") or []} for d in (old, new)]
    lines.append(f"Actions: {len(act[0])} -> {len(act[1])}" + "".join(f"; {w} {some(' '.join(map(str, t)) for t in sorted(s, key=str))}" for w, s in (("new", act[1] - act[0]), ("gone", act[0] - act[1])) if s))
    for field in ("rank", "decision"):
        ch = [f"{s} {(wo.get(s) or {}).get(field)} -> {(wn.get(s) or {}).get(field)}" for s in sorted({*wo, *wn}) if (wo.get(s) or {}).get(field) != (wn.get(s) or {}).get(field)]
        lines.append(f"{field.capitalize()} differs for {len(ch)}" + (f": {some(ch)}" if ch else ""))
    fl = [{(r["symbol"], r["type"]): r["level"] for r in d.get("red_flags") or []} for d in (old, new)]
    ch = [f"{' '.join(k)} {fl[0].get(k)} -> {fl[1].get(k)}" for k in sorted({*fl[0], *fl[1]}) if fl[0].get(k) != fl[1].get(k)]
    lines.append(f"Red flags differ: {len(ch)}" + (f": {some(ch)}" if ch else ""))
    parts = Counter(p[0] if p[0] != "todays_list" else "/".join(p[:2]) for p in diff)
    lines.append(f"All fields that differ: {len(diff)}")
    for part, n in parts.most_common(15):
        p = next(q for q in diff if (q[0] if q[0] != "todays_list" else "/".join(q[:2])) == part)
        lines.append(f"  {part}: {n}, e.g. {' > '.join(p[1:])[:110]}: {str(a.get(p, '(not there)'))[:90]} -> {str(b.get(p, '(not there)'))[:90]}")
    return lines


def cmd_lists(a) -> int:
    files, rc = changed_files(a.old, a.new), 0
    now = (a.now and dt.datetime.fromisoformat(a.now) or dt.datetime.now(IST)).isoformat(timespec="seconds")
    for name, companies, quality in LISTS:
        title = f"The list, old and new code: {name}"
        if not touches(files, "engine/"):
            report(title, ["Nothing under engine/ changed."])
            continue
        old, new, err = both(a, "dump-list", "--now", now, "--companies", companies, "--quality", quality)
        if new is None or old is None:
            report(title, [f"Could not be compared. {err}"])
            rc |= new is None
            continue
        report(title, compare_lists(old, new))
    return rc


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("what", choices=("tests", "flags", "lists", "dump-flags", "dump-list"))
    for name in ("--old", "--new", "--data", "--tree", "--out"):
        ap.add_argument(name, type=lambda s: Path(s).resolve())
    for name in ("--now", "--companies", "--quality"):
        ap.add_argument(name)
    ap.add_argument("--workers", type=int, default=4, help="1 = without pytest-xdist")
    a = ap.parse_args(argv)
    return {"tests": cmd_tests, "flags": cmd_flags, "lists": cmd_lists, "dump-flags": dump_flags, "dump-list": dump_list}[a.what](a)


if __name__ == "__main__":
    sys.exit(main())
