"""Last Audit 1, Block 1 of the fixes (2 Jan 2027): news and red flags - LA09-3, LA09-4, LA09-5, LA09-14, LA14-6, LA03-1, LA03-2, LA03-4, LA03-5.
Headlines and texts are made up in the style of real ones unless a line says "real". No network."""
from __future__ import annotations

import datetime as dt
import hashlib
import json

import pytest
import yaml
from decision_helpers import env, run
from test_audit_1_part_01 import CONF, ROOT, SUSP, UNI, V, filing, official
from test_audit_1_part_03 import MAPPER, flag, git

import validate_latest_json as vlj
from decision import newsfeed, redfeed
from decision import todays_list as tl
from news import feeds
from redflags import company_map as cm
from redflags import filings, rules

IST = feeds.IST
CFG = {**feeds.load_config(), "pause_between_feeds_s": 0}
HOLIDAYS = feeds.load_holidays()
FRI, MON = dt.date(2027, 1, 1), dt.date(2027, 1, 4)
GD = next(f for f in CFG["feeds"] if f.get("format") == "gdelt")


def at(day, hhmm):
    return dt.datetime.combine(day, dt.time.fromisoformat(hhmm), IST)


def a_read(now, per_hour=1.0, entries=35, date=None):
    """One read: every feed holds its newest `entries`, one each 1/per_hour hours, back from `now`; the address is the time of print."""
    step = dt.timedelta(hours=1 / per_hour)
    first = dt.datetime.fromtimestamp(now.timestamp() // step.total_seconds() * step.total_seconds(), IST)
    times = [first - step * k for k in range(entries)]

    def words(f, t):                                       # no two titles are alike, or they would count as one story
        h = hashlib.sha256((f["id"] + str(t)).encode()).hexdigest()
        return " ".join(h[k:k + 6] for k in range(0, 48, 6))

    def get(f):
        if f.get("format") == "gdelt":
            return b"{}"
        return feeds.synthetic_rss([("SYNTHETIC " + words(f, t), f"https://example.invalid/{f['id']}/{t:%m%d%H%M}", t) for t in times])
    return feeds.run(CFG, date=date or now.date(), now=now, holidays=HOLIDAYS, mapper=feeds.HeadlineMapper(None, [], []), get=get)


def stored(root, *docs):
    for d in docs:
        feeds.write(d, root / d["date"], merge_existing=True)
    return root


# ---------------------------------------------------------------- LA09-3: the hours that no read reached
def test_a_full_feed_names_the_hours_it_did_not_reach(tmp_path):
    """Real, Mon 28 Dec 2026: last read Thu 19:22, Mint's list began on Sunday 16:18: 69 hours never read, state "ok"."""
    root = stored(tmp_path, a_read(at(FRI, "19:20")), a_read(at(MON, "08:40")))
    doc, err = feeds.load_today(root, MON.isoformat())
    assert err is None and {(g["from_ist"], g["to_ist"]) for g in doc["not_read"]} == {("2027-01-01T19:20:00+05:30", "2027-01-02T22:30:00+05:30")}
    assert "et_default" not in {g["feed"] for g in doc["not_read"]} and GD["id"] not in {g["feed"] for g in doc["not_read"]}
    st = feeds.status_entry(doc, None, MON.isoformat())
    assert st["status"] == "ok" and "Mint (markets) 1 Jan 19:20 to 2 Jan 22:30" in st["error"] and st["not_read"] == doc["not_read"]
    ns = tl.news_status(None, None, None, None, st)
    assert next(r for r in ns["sources"] if r["source"] == "HEADLINES")["status"] == "PARTIAL" and "Headlines not read: ET (markets)" in ns["note"]


def test_reads_on_the_weekend_close_the_hole_and_bring_their_headlines(tmp_path):
    sat, sun = dt.date(2027, 1, 2), dt.date(2027, 1, 3)
    root = stored(tmp_path, a_read(at(FRI, "19:20")), *[a_read(at(d, h)) for d in (sat, sun) for h in ("11:40", "23:45")], a_read(at(MON, "08:40")))
    doc, _ = feeds.load_today(root, MON.isoformat())
    assert doc["not_read"] == [] and feeds.status_entry(doc, None, MON.isoformat())["error"] is None
    mint = [i["published_ist"] for i in doc["items"] if i["feed_id"] == "mint_markets"]
    assert len(mint) == len(set(mint)) == 66 and min(mint) == "2027-01-01T15:30:00+05:30" and mint == sorted(mint, reverse=True)
    assert len([i for i in json.loads((root / "2027-01-04/news_feeds_2027-01-04.json").read_text())["items"] if i["feed_id"] == "mint_markets"]) == 35      # stored once


def test_the_evening_read_of_the_same_day_keeps_the_mornings_reach(tmp_path):
    tue = dt.date(2027, 1, 5)
    root = stored(tmp_path, a_read(at(MON, "19:20"), 3), a_read(at(tue, "08:40"), 2), a_read(at(tue, "19:20"), 5))
    day = json.loads((root / "2027-01-05/news_feeds_2027-01-05.json").read_text())
    assert next(f for f in day["feeds"] if f["id"] == "mint_markets")["reads"] == [
        ["2027-01-04T15:30:00+05:30", "2027-01-05T08:40:00+05:30"], ["2027-01-05T12:30:00+05:30", "2027-01-05T19:20:00+05:30"]]
    gaps = {(g["from_ist"][5:16], g["to_ist"][5:16]) for g in feeds.load_today(root, "2027-01-05")[0]["not_read"]}
    assert gaps == {("01-05T08:40", "01-05T12:30")}


def test_a_failed_read_and_a_short_pause_are_no_hole_of_their_own(tmp_path):
    a, b = a_read(at(MON, "08:40"), 2), a_read(at(MON, "09:00"), 2)
    for f in b["feeds"]:
        if "reads" in f:
            f.update(status="failed", error="FeedError: HTTP 503", reads=[])
    doc, _ = feeds.load_today(stored(tmp_path, a_read(at(FRI, "23:45"), 2), a, b), MON.isoformat())
    assert {g["to_ist"][:16] for g in doc["not_read"]} == {"2027-01-03T15:30"}                       # up to the last read that answered
    near = {**a, "feeds": [{**f, "reads": [["2027-01-01T15:55:00+05:30", "2027-01-04T08:40:00+05:30"]]} if "reads" in f else f for f in a["feeds"]]}
    assert feeds.not_read([near], a["window"]) == []


def test_a_file_from_before_the_change_and_a_damaged_list_of_reads(tmp_path):
    old = a_read(at(FRI, "19:19"))
    for f in old["feeds"]:
        f.pop("reads", None)
    doc, _ = feeds.load_today(stored(tmp_path, old, a_read(at(MON, "08:40"))), MON.isoformat())
    assert {g["from_ist"][:16] for g in doc["not_read"]} == {"2027-01-01T19:19"}
    for bad in ("x", [["2027-01-01T19:19:00+05:30"]], [["b", "a"]], [["2027-01-01T19:19:00", "2027-01-01T19:20:00"]], None):
        assert any("reads" in e for e in feeds.validate_doc({**doc, "feeds": [{**doc["feeds"][0], "reads": bad}]}))


@pytest.fixture
def branch(tmp_path, monkeypatch):
    """A bare copy of branch news-feeds with one file on it."""
    git(tmp_path, "init", "-q", "--bare", "-b", "news-feeds", "o.git")
    git(tmp_path, "clone", "-q", str(tmp_path / "o.git"), "s")
    git(tmp_path / "s", "config", "user.name", "t"), git(tmp_path / "s", "config", "user.email", "t@example.invalid")
    (tmp_path / "s/README").write_text("x"), git(tmp_path / "s", "checkout", "-q", "-B", "news-feeds")
    git(tmp_path / "s", "add", "-A"), git(tmp_path / "s", "commit", "-q", "-m", "seed"), git(tmp_path / "s", "push", "-q", "origin", "news-feeds")
    monkeypatch.setenv("FEEDS_REMOTE", str(tmp_path / "o.git"))
    monkeypatch.setenv("FEEDS_SLEEP_S", "0")
    return tmp_path


def test_two_jobs_that_write_the_same_day_file_lose_nothing(branch):
    """The daily run's checkout is older than the read of the other job: its push is refused, and `merge` joins both."""
    early, late = a_read(at(MON, "08:20"), 2), a_read(at(MON, "08:40"), 4)
    assert feeds.push([early], "read").startswith("pushed: 2027-01-04/news_feeds_2027-01-04.json")
    mine = stored(branch / "run", late)
    assert feeds.main(["merge", "--from", str(mine)]) == 0
    doc = json.loads(git(branch / "o.git", "show", "news-feeds:2027-01-04/news_feeds_2027-01-04.json"))
    links = {i["link"] for d in (early, late) for i in d["items"]}
    assert {i["link"] for i in doc["items"]} == links and [r["generated_at_ist"][11:16] for r in doc["runs"]] == ["08:20", "08:40"]
    assert "deploymentEnabled" in git(branch / "o.git", "show", "news-feeds:website/vercel.json")
    assert feeds.main(["merge", "--from", str(mine)]) == 0                                             # twice: the same file
    assert json.loads(git(branch / "o.git", "show", "news-feeds:2027-01-04/news_feeds_2027-01-04.json"))["items"] == doc["items"]
    later = feeds.merge_with_existing(early, late)
    assert later["generated_at_ist"] == late["generated_at_ist"]                                       # the later read speaks for the day


def test_the_command_read_puts_one_read_on_the_branch(branch, monkeypatch, capsys):
    fix = branch / "fix"
    fix.mkdir()
    assert feeds.main(["read", "--fixtures", str(fix)]) == 1 and "nothing to put" in capsys.readouterr().out          # every feed failed
    now = dt.datetime.now(IST)
    (fix / "mint_markets.xml").write_bytes(feeds.synthetic_rss([("SYNTHETIC one", "https://example.invalid/1", now - dt.timedelta(minutes=5))]))
    monkeypatch.setattr(feeds, "load_config", lambda *a: CFG)
    assert feeds.main(["read", "--fixtures", str(fix)]) == 0
    assert git(branch / "o.git", "ls-tree", "-r", "--name-only", "news-feeds").count("news_feeds_") == 1
    monkeypatch.setenv("FEEDS_REMOTE", str(branch / "none.git"))
    monkeypatch.setattr(feeds.branch_push.time, "sleep", lambda s: None)
    assert feeds.main(["read", "--fixtures", str(fix)]) == 1 and "::warning::branch news-feeds not pushed" in capsys.readouterr().out


def test_every_start_of_the_filings_job_reads_the_headlines_and_never_turns_it_red():
    job = yaml.safe_load((ROOT / ".github/workflows/filings_fetch.yml").read_text(encoding="utf-8"))["jobs"]["headlines"]
    assert job["continue-on-error"] is True and "needs" not in job and "if" not in job and job["permissions"] == {"contents": "write"}
    assert "refs/heads/main" in job["steps"][0]["run"] and job["steps"][-1]["run"] == "python3 engine/news/feeds.py read"
    daily = (ROOT / ".github/workflows/daily_run.yml").read_text(encoding="utf-8")
    assert "python engine/news/feeds.py merge --from .data/news-feeds && exit 0" in daily and "--rebase origin news-feeds" not in daily


# ---------------------------------------------------------------- LA09-4: GDELT's titles without the 's
def gdelt(title, link):
    rows = {"articles": [{"url": link, "title": title, "seendate": "20270104T020000Z", "domain": "livemint.com"}]}
    return feeds.parse_gdelt(json.dumps(rows).encode(), GD["domains"])[0]["title"]


@pytest.mark.parametrize("title,page,want", [
    ("NCLT rejects Paytm ₹3.6 crore insolvency plea against WinZO", "nclt-rejects-paytms-rs3-6-crore-insolvency-plea-against-winzo-20057273.htm", "Paytm's ₹3.6"),       # real address
    ("NCLT rejects Paytm Rs 3.6 crore insolvency plea against WinZO", "nclt-rejects-paytm-s-rs-3-6-crore-insolvency-plea-against-winzo-1.html", "Paytm's Rs 3.6"),
    ("RBI complete list", "check-rbis-complete-list-1.html", "RBI's complete"), ("What driving the stock?", "what-s-driving-the-stock-1.html", "What's driving"),
    ("Paytm shares rise", "paytm-shares-rise-1.html", "Paytm shares rise"), ("Dow, S&P 500 rise", "dow-s-p-500-rise-1.html", "Dow, S&P 500"),
    ("Indian banks gain", "indian-banks-gain-1.html", "Indian banks gain")])
def test_gdelt_titles_without_the_apostrophe(title, page, want):
    assert want in gdelt(title, "https://www.livemint.com/companies/news/" + page)


def test_the_sense_of_a_headline_comes_back_with_it():
    link = "https://www.livemint.com/companies/nclt-rejects-paytm-s-rs-3-6-crore-insolvency-plea-against-winzo-1.html"
    bare = "NCLT rejects Paytm ₹3.6 crore insolvency plea against WinZO over unpaid ad bills"
    assert flag(bare) == ("PAYTM", "insolvency_or_nclt") and flag(gdelt(bare, link)) is None


@pytest.mark.parametrize("title,symbol", [
    ("USFDA issues warning letter to Dr. Reddy Laboratories over plant lapses", "DRREDDY"), ("USFDA issues warning letter to Divi Laboratories", "DIVISLAB"),
    ("USFDA issues warning letter to Dr. Reddy's Laboratories over plant lapses", "DRREDDY"), ("USFDA issues warning letter to Divi's Laboratories", "DIVISLAB")])
def test_a_name_with_an_apostrophe_is_found_without_it(title, symbol):
    assert flag(title) == (symbol, "sebi_or_regulator_order")


# ---------------------------------------------------------------- LA09-5: GDELT's copy of a page
T, LINK = "USFDA issues warning letter to Dr. Reddy's Laboratories over plant lapses", "https://www.livemint.com/companies/x-1.html"


def item(title, feed, when, link=LINK):
    sym = MAPPER.map(title)[0]
    return {"source": "Mint", "feed_id": feed, "title": title, "link": link, "published_ist": when, "symbol": sym, "redflag_type": feeds.redflag_type(title, sym)}


def day(*items, now):
    return {**a_read(now, entries=0), "items": feeds.merge(list(items)), "generated_at_ist": now.isoformat()}


def test_a_gdelt_copy_never_replaces_the_newsrooms_own():
    own, copy = item(T, "mint_companies", "2027-01-04T07:10:00+05:30"), item("USFDA letter to drug maker", GD["id"], "2027-01-04T11:30:00+05:30")
    m = feeds.merge_with_existing(day(copy, now=at(MON, "19:20")), day(own, now=at(MON, "08:40")))
    assert [(i["title"], i["symbol"], i["published_ist"][11:16], i["feed_ids"]) for i in m["items"]] == [(T, "DRREDDY", "07:10", [GD["id"], "mint_companies"])]
    assert len(feeds.redflag_items([m])) == 1
    # the other way round too: a flag that only GDELT's shortened title carries gives way to the newsroom's own headline
    false = item("NCLT rejects Paytm Rs 3.6 crore insolvency plea against WinZO", GD["id"], "2027-01-04T07:10:00+05:30")
    own = item("NCLT rejects Paytm's Rs 3.6 crore insolvency plea against WinZO", "mint_companies", "2027-01-04T07:00:00+05:30")
    for got in (feeds.merge_with_existing(day(own, now=at(MON, "19:20")), day(false, now=at(MON, "08:40")))["items"], feeds.merge([false, own])):
        assert [(i["symbol"], i["redflag_type"]) for i in got] == [("PAYTM", None)] and got[0]["feed_ids"] == [GD["id"], "mint_companies"]


def test_a_newer_title_of_the_same_newsroom_keeps_the_flag_of_the_first():
    a, b = item(T, "mint_companies", "2027-01-04T07:10:00+05:30"), item("Drug maker responds to USFDA", "mint_markets", "2027-01-04T07:10:00+05:30")
    m = feeds.merge_with_existing(day(b, now=at(MON, "19:20")), day(a, now=at(MON, "08:40")))
    assert [(i["title"], i["symbol"]) for i in m["items"]] == [(T, "DRREDDY")]


def test_only_gdelt_feeds_have_a_gdelt_id(tmp_path):
    cfg = json.loads(feeds.CONFIG.read_text(encoding="utf-8"))
    cfg["feeds"][0]["id"] = "gdelt_x"
    (tmp_path / "c.json").write_text(json.dumps(cfg))
    with pytest.raises(ValueError, match="begins with gdelt"):
        feeds.load_config(tmp_path / "c.json")


# ---------------------------------------------------------------- LA09-14: a small first letter; a block deal
def test_eclerx_and_block_deal():
    assert flag("SEBI raids eClerx") == ("ECLERX", "sebi_or_regulator_order")
    assert MAPPER.map("eClerx named star performer in Everest Group’s F&A Assessment")[0] == "ECLERX"                  # real
    assert flag("Sansera Engineering Block Deal: Promoters likely to sell 5.57% stake at ₹5,300 floor price") == ("SANSERA", "promoter_exit_or_large_sale")      # real
    assert MAPPER.map("3M raises guidance")[0] is None and flag("SEBI searches for new chairman at eClerx event") is None


# ---------------------------------------------------------------- LA14-6: a search at the group
def group_flags(title):
    sym = MAPPER.map(title)[0]
    doc = {"items": [{"symbol": sym, "redflag_type": feeds.redflag_type(title, sym), "title": title, "link": LINK, "source": "Mint", "published_ist": "2026-12-15T19:37:00+05:30"}]}
    return feeds.redflag_items([doc])


@pytest.mark.parametrize("title,want", [
    ("Income Tax Department conducts searches at Anand Rathi Group offices in Mumbai", ["ANANDRATHI"]),                         # real, 15 Dec 2026
    ("Income Tax conducts searches at Anand Rathi Group's offices in Mumbai; matter relates to client transactions: Report", ["ANANDRATHI"]),     # real
    ("ED raids Anand Rathi Group offices", ["ANANDRATHI"]), ("ED raids Vedanta group premises", ["VAML", "VEDL", "VEDPOWER", "VISL", "VOGL"]),
    ("ED raids Reliance Group offices", ["RPOWER"]),                                                                            # Anil Ambani's group
    ("ED raids Essel Group's Subhash Chandra in 3 LIC Housing Finance loan case", []),                                          # real: no listed company begins so
    ("Anand Rathi Group opens new office", []), ("Anand Rathi Group sees Nifty at 30,000", []), ("ED raids 17 premises in Mumbai", []),
    ("No search at Anand Rathi Group offices, says company", [])])
def test_a_search_at_the_group_is_named_on_its_company(title, want):
    assert sorted(i["symbol"] for i in group_flags(title)) == want


def test_a_search_at_the_group_blocks_a_buy_and_says_that_it_is_the_group():
    it = group_flags("Income Tax Department conducts searches at Anand Rathi Group offices in Mumbai")[0]
    got = rules.evaluate([], [], lambda **k: cm.resolve(UNI, **k), now=dt.datetime(2026, 12, 16, 8, 0, tzinfo=IST), headline_items=[it])["groups"]
    assert [(g["symbol"], g["level"]) for g in got] == [("ANANDRATHI", SUSP)] and "at the group" in got[0]["reasons"][0]


# ---------------------------------------------------------------- LA03-2: a better grade
@pytest.mark.parametrize("text", [
    "that CARE has revised the rating of the bank facilities from CARE D to CARE BB-.", "that ICRA has revised the long-term rating from [ICRA]D to [ICRA]BB+.",
    "that India Ratings has revised the issuer rating to IND BB from IND D.", "that CRISIL has revised the rating from 'CRISIL D' to 'CRISIL B+/Stable'.",
    "that CARE has revised the ratings from CARE D / CARE D to CARE BB- / CARE A4.", "that CARE has revised the rating from CARE B (Issuer Not Cooperating) to CARE BB.",
    "that the rating of CARE BB is the same: revised from CARE BB; Negative to CARE BB; Stable."])
def test_a_better_grade_below_investment_grade_is_no_event(text):
    assert filing(text, V) == "NONE"


@pytest.mark.parametrize("text", [
    "that CARE has revised the rating from CARE BB to CARE D.", "that CARE has revised the rating of its bank facilities to CARE D.",
    "that ICRA has revised the rating to [ICRA]D from [ICRA]BBB-.", "that CARE has revised the ratings from CARE BB- / CARE A4 to CARE D / CARE D.",
    "that CARE has revised the ratings of Loan A from CARE D to CARE BB- and of Loan B from CARE BBB to CARE D.", "that CARE has revised the rating from CARE BBB- to CARE BB+.",
    "that CARE has revised the rating from CARE D to CARE D (Issuer Not Cooperating)."])
def test_a_lower_grade_still_is(text):
    assert filing(text, V) == CONF


def test_one_grade_up_and_one_down_in_a_list_stays():
    assert filing("that CARE has revised the ratings from CARE D / CARE A4 to CARE C / CARE D.", V) == CONF


# ---------------------------------------------------------------- LA03-5: barred, prohibited
@pytest.mark.parametrize("text", [
    "that SEBI has barred the Company from accessing the securities market.", "that SEBI has prohibited the Company from accessing the securities market.",
    "that SEBI has, by its order, prohibited the Company and its directors from accessing the capital market for two years.",
    "that the Company has been prohibited by SEBI from buying, selling or dealing in the securities market.", "that SEBI has debarred the Company from the securities market."])
def test_barred_and_prohibited_count_like_debarred(text):
    assert filing(text, V) == CONF


@pytest.mark.parametrize("text", [
    "that the trading window is closed and designated persons are prohibited from dealing in the securities of the Company as per SEBI regulations.",
    "that SEBI has prohibited ABC Brokers Limited from accessing the securities market.", "that the Company is not prohibited by SEBI from accessing the securities market."])
def test_a_trading_window_and_an_order_on_somebody_else_are_none(text):
    assert filing(text, V) != CONF


def test_the_trading_window_gives_no_flag_at_all():
    assert filing("that the trading window is closed and designated persons are prohibited from dealing in the securities of the Company as per SEBI regulations.", V) == "NONE"
    assert official(f"SEBI order prohibiting {V} from accessing the securities market") == CONF


# ---------------------------------------------------------------- LA03-4: a warning about fraud
@pytest.mark.parametrize("title", [
    "Cyber frauds to rise in 2027, warns Yes Bank MD", "HDFC Bank flags rising digital fraud across lenders", "Customers must watch out for KYC fraud, says IndusInd Bank",
    "Yes Bank cautions customers against growing UPI fraud", "Beware of fraudsters offering quick loans: HDFC Bank"])
def test_a_warning_about_fraud_is_no_fraud(title):
    assert flag(title) is None


@pytest.mark.parametrize("title,symbol", [
    ("IndusInd Bank flags fraud of Rs 50 crore at Pune branch", "INDUSINDBK"), ("IndusInd Bank flags rising fraud in its loan book", "INDUSINDBK"),
    ("Fraud by employees on the rise, says IndusInd Bank audit", "INDUSINDBK"), ("Yes Bank warns of rising losses after fraud", "YESBANK"),
    ("IndusInd Bank says fraud found in microfinance portfolio", "INDUSINDBK"), ("Yes Bank flags fraud", "YESBANK")])
def test_a_fraud_at_the_bank_itself_keeps_its_flag(title, symbol):
    assert flag(title) == (symbol, "fraud_or_forensic")


# ---------------------------------------------------------------- LA03-1: a stored day that cannot be read
def test_an_earlier_day_that_cannot_be_read_is_named(tmp_path):
    for d in ("2027-01-03", "2027-01-04"):
        feeds.write(a_read(at(dt.date.fromisoformat(d), "08:40")), tmp_path / d)
    bad = []
    assert len(feeds.load_window(tmp_path, "2027-01-04", 7, bad=bad)) == 2 and bad == []                # days without a file are no fault
    p = tmp_path / "2027-01-03/news_feeds_2027-01-03.json"
    p.write_bytes(p.read_bytes()[:-200])
    assert len(feeds.load_window(tmp_path, "2027-01-04", 7, bad=bad)) == 1 and len(bad) == 1 and "2027-01-03" in bad[0]
    facts = tmp_path / "facts/2026-12-16"
    facts.mkdir(parents=True)
    (facts / "facts_2026-12-16.json").write_text("{")
    worse = []
    assert newsfeed.load_window(tmp_path / "facts", "2027-01-04", 31, bad=worse) == [] and worse[0].startswith("2026-12-16: unreadable")
    st = redfeed.lookback_status({"newspapers": worse, "headlines": bad}, {"filings": {"bad": ["2026-12-24: unreadable (JSONDecodeError)"]},
                                                                          "archive": {"rejected": ["official_2026-12-29.json: unreadable (JSONDecodeError)"]}}, "2027-01-04")
    assert st["status"] == "failed" and st["unread"] == ["newspapers of 16 Dec 2026", "headlines of 03 Jan 2027", "NSE filings of 24 Dec 2026",
                                                         "SEBI, RBI and IBBI lists of 29 Dec 2026"]
    assert redfeed.lookback_status({"newspapers": [], "headlines": []}, {}, "2027-01-04")["status"] == "ok"


def test_no_stock_is_clear_when_a_stored_day_cannot_be_read(tmp_path):
    e = env(tmp_path)
    good = run(e)["doc"]
    assert good["todays_list"]["news_status"]["lookback_unread"] == [] and not vlj.validate(good, require_version="2.1")
    facts = e["news"] / "2026-11-20"
    facts.mkdir()
    (facts / "facts_2026-11-20.json").write_text("{")
    res = run(e)
    d, ns = res["doc"], res["doc"]["todays_list"]["news_status"]
    assert ns["lookback_unread"] == ["newspapers of 20 Nov 2026"] and "newspapers of 20 Nov 2026" in ns["note"] and not vlj.validate(d, require_version="2.1")
    pills = [p for r in d["todays_list"]["buy"] + d["todays_list"]["watch"] for p in r["checks"]["pills"] if p["id"] == "RED_FLAGS"]
    assert pills and not [p for p in pills if p["state"] == "PASS"] and any(p["state"] == "NOT_CHECKED" for p in pills)
    assert any(n.startswith("SCORECARD_DAYS_MISSING") for n in res["notes"])
    ns["lookback_unread"] = []
    assert any("lookback_unread" in x for x in vlj.validate(d, require_version="2.1"))


def test_a_filings_file_that_cannot_be_read_reaches_the_same_line(tmp_path):
    (tmp_path / "2026-12-24").mkdir()
    (tmp_path / "2026-12-24/filings_2026-12-24.json").write_text("{")
    bad = filings.load_window(tmp_path, at(FRI, "08:40"), 30)[1]["bad"]
    assert redfeed.lookback_status({}, {"filings": {"bad": bad}}, "2027-01-01")["unread"] == ["NSE filings of 24 Dec 2026"]
