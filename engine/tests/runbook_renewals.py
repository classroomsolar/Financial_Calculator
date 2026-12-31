"""Audit 1, P8-1: types the renewals of the runbook (README.md 5.2, part C) into a copy of the repo, word for word, and runs
tests there on the day they are due. A renewal that turns a test red could never be merged ("Red check = do not merge").

The entries are the runbook's own paste-ready lines; their values are the values in force (no rate is invented) and their links
are placeholders. Nothing is written to the repo. The clock of the copy's Python (its child processes too) is moved by a small
sitecustomize.py, because `ci` installs pytest and pyyaml only."""
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
REPO = ENGINE.parent
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
COST_LINKS = {"tbill_91d_cutoff_yield": "https://www.rbi.org.in/Scripts/BS_PressReleaseDisplay.aspx?prid=1"}
LINK = "https://nsearchives.nseindia.com/content/circulars/TEST.pdf"
CLOCK = '''import datetime as _d, os as _o, time as _t
_s = _o.environ.get("TEST_CLOCK")
if _s:
    _shift = _d.datetime.fromisoformat(_s).timestamp() - _t.time()
    _time, _date, _dt = _t.time, _d.date, _d.datetime
    class _M(type):
        def __instancecheck__(c, x): return isinstance(x, c._real)
        def __subclasscheck__(c, x): return issubclass(x, c._real)
    class date(_date, metaclass=_M):
        _real = _date
        @classmethod
        def today(c): r = _dt.fromtimestamp(_time() + _shift); return c(r.year, r.month, r.day)
    class datetime(_dt, metaclass=_M):
        _real = _dt
        @classmethod
        def now(c, tz=None): return c.fromtimestamp(_time() + _shift, tz)
        @classmethod
        def utcnow(c): return c.fromtimestamp(_time() + _shift, _d.timezone.utc).replace(tzinfo=None)
        @classmethod
        def today(c): return c.now()
    _t.time = lambda: _time() + _shift
    _d.date, _d.datetime = date, datetime
'''


def _day(x) -> dt.date:
    return dt.date.fromisoformat(str(x)[:10])


def lines() -> dict:
    """The paste-ready entries of part C by what they are for, as text with the runbook's own words to fill in."""
    book = (REPO / "README.md").read_text(encoding="utf-8").split("\n### 5.2 ", 1)[1].split("\n### 5. ", 1)[0]
    blocks = re.findall(r"^```json\n(.*?)\n```$", book, re.S | re.M)
    names = {"NEW_RATE": "rate", "source_title": "circular", "HOLIDAY_DATE": "holiday", "EQUITY_FACTOR": "split", "UNEXPLAINED_MOVE": "fall"}
    out = {name: b for word, name in names.items() for b in blocks if word in b}
    assert len(out) == len(blocks) == 5, "the runbook has other entries now: teach them to runbook_renewals.py"
    return out


def fill(text: str, **words) -> dict:
    for k in sorted(words, key=len, reverse=True):
        text = text.replace(k, str(words[k]))
    return json.loads(text)


def copy_repo(to: Path) -> Path:
    names = subprocess.run(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"], cwd=REPO, check=True,
                           capture_output=True, text=True).stdout.split("\0")
    for n in filter(None, names):
        if (REPO / n).is_file():
            (to / n).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(REPO / n, to / n)
    git = ["git", "-c", "user.name=test", "-c", "user.email=test@example.invalid"]
    for a in (["init", "-q"], ["add", "-A"], ["commit", "-qm", "copy"]):
        subprocess.run([*git, *a], cwd=to, check=True, capture_output=True)
    return to


def _edit(p: Path, change) -> None:
    d = json.loads(p.read_text(encoding="utf-8"))
    change(d)
    p.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")


def due(config: Path = ENGINE / "config") -> list[tuple[dt.date, str]]:
    """(last day, name) of everything part C renews with an entry; a price jump comes on the first of them."""
    sys.path.insert(0, str(ENGINE))
    from ops import expiry
    costs = json.loads((config / "costs_tax.json").read_text(encoding="utf-8"))
    hol = json.loads((config / "nse_holidays.json").read_text(encoding="utf-8"))
    guard = json.loads((config / "live_guard.json").read_text(encoding="utf-8"))
    out = [(_day(min(e[k] for k in ("valid_until", "review_by") if e.get(k))), key) for sec in expiry.COSTS_FAMILIES
           for key, v in costs[sec].items() if isinstance(v, list) for e in [max(v, key=lambda x: x["effective_from"])]]
    out += [(_day(guard["review_by"]), "live_guard"), (_day(max(hol["valid_until"].values())), "holidays")]
    first = min(out)[0]
    return sorted(out + [(first, "split"), (first, "fall")])


def type_in(root: Path, name: str, end: dt.date) -> None:
    """One renewal by the runbook: the entry in force ends on `end`."""
    cfg, t, nxt = root / "engine" / "config", lines(), end + dt.timedelta(days=1)
    if name == "live_guard":
        _edit(cfg / "live_guard.json", lambda d: d.update(as_of=nxt.isoformat(), review_by=(nxt + dt.timedelta(days=365)).isoformat()))
    elif name == "holidays":
        year = end.year + 1
        day = next(d for d in (dt.date(year, 1, n) for n in range(20, 31)) if d.weekday() < 5)

        def add(d):
            d["amendments"].append(fill(t["circular"], LINK=LINK, YEAR=year))
            d["valid_until"][str(year)] = f"{year}-12-31"
            d["years"][str(year)] = [fill(t["holiday"], HOLIDAY_DATE=day, NAME="TEST PLACEHOLDER")]
        _edit(cfg / "nse_holidays.json", add)
    elif name in ("split", "fall"):
        jump = max(d for d in (end - dt.timedelta(days=n) for n in range(4)) if d.weekday() < 5)
        words = dict(SYMBOL="MARICO", OLD_BY_NEW=0.5, JUMP_DATE=jump, LINK=LINK, TODAY=end, WHAT_YOU_SAW="TEST PLACEHOLDER")
        file = "corporate_action_overrides.json" if name == "split" else "series_review.json"
        _edit(cfg / file, lambda d: d["rows"].append(fill(t[name], **words)))
    else:
        def add(d):
            sec = next(v for v in d.values() if isinstance(v, dict) and isinstance(v.get(name), list))
            last = max(sec[name], key=lambda e: e["effective_from"])
            start = end if name == "tbill_91d_cutoff_yield" else nxt            # its row: START_DATE = the date of that release
            days = {"tbill_91d_cutoff_yield": 91, "ppf_rate": 89}.get(name, 364)
            sec[name].append({**fill(t["rate"], NEW_RATE=0, START_DATE=start, END_DATE=start + dt.timedelta(days=days),
                                     LINK=COST_LINKS.get(name, LINK)), "value": last["value"]})
        _edit(cfg / "costs_tax.json", add)


def run_tests(root: Path, day: dt.date, args: list[str], plug: Path) -> subprocess.CompletedProcess:
    plug.mkdir(exist_ok=True)
    (plug / "sitecustomize.py").write_text(CLOCK, encoding="utf-8")
    env = {**os.environ, "PYTHONPATH": str(plug), "TEST_CLOCK": dt.datetime.combine(day, dt.time(12), IST).isoformat()}
    return subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--tb=line", *args], cwd=root, env=env,
                          capture_output=True, text=True, timeout=7200)
