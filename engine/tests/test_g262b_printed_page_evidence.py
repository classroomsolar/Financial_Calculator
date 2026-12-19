"""G262 part 2 (Check 3 list, D141 (2) note, D145): the paper's own printed page (`printed_page`, the Gemini reader,
G113) goes past the newspaper item and the flat red-flag fact (part 1, #219) to the red-flag EVIDENCE (red_flags[]
evidence, stock_news red-flag refs) and to the Today's list rows that copy a news source line (stock_news company
news and calls, the row's news items, expert-called calls). Additive only, schema 2.1: a source without a printed
page gives exactly the old output (no key). The PDF page (`page`, 'p.N') stays the key for de-duplication and
matching; the grouping of unresolved newspaper red flags is unchanged."""
import copy
import datetime as dt
import json
import sys
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))
from decision import todays_list as tl  # noqa: E402
from news import stock_layer  # noqa: E402
from redflags import company_map, news_adapter, rules, sources  # noqa: E402
import validate_latest_json as v  # noqa: E402

FIX = ENGINE / "tests" / "fixtures" / "redflags"
NOW = dt.datetime(2026, 12, 8, 7, 30, tzinfo=sources.IST)
UNI = company_map.Universe.load(FIX / "SYNTHETIC_universe.csv")
DOC_2B = json.loads((FIX / "news_facts_2B_SYNTHETIC.json").read_text(encoding="utf-8"))


# ---------------------------------------------------------------- red-flag evidence (engine/redflags/rules.py)
def _doc(printed, page=9):
    """DOC_2B's first red flag (SYN_ALPHA), read by the Gemini reader at PDF page `page` (printed folio `printed`)."""
    doc = copy.deepcopy(DOC_2B)
    first = doc["items"]["red_flags"][0]
    items = []
    for i, p in enumerate(printed if isinstance(printed, list) else [printed]):
        it = copy.deepcopy(first)
        it["id"] = f"{first['id']}-{i}"
        it["source"].update(page=page[i] if isinstance(page, list) else page, unit="pdf_page", reader="gemini")
        if p is not None:
            it["source"]["printed_page"] = p
        items.append(it)
    doc["items"]["red_flags"] = items
    return doc


def _result(doc):
    """rules.evaluate on the adapted facts (the levelled groups, before engine/redflags/output.py shapes them)."""
    facts, ignored = news_adapter.from_news_facts(doc)
    return rules.evaluate([], facts, lambda **kw: company_map.resolve(UNI, **kw), now=NOW,
                          pre_ignored=list(ignored))


def _evidence(doc):
    rows = [g for g in _result(doc)["groups"] if g["symbol"] == "SYN_ALPHA"]
    assert len(rows) == 1
    return rows[0]["evidence"]


def test_gemini_red_flag_evidence_carries_the_printed_page_and_the_pdf_page():
    ev = _evidence(_doc(7))
    assert len(ev) == 1
    e = ev[0]
    assert e["page"] == 9                                  # the PDF page: the key, unchanged
    assert e["printed_page"] == 7                          # the paper's own folio, a field of its own
    assert e["page_label"] == "p.7 (printed)"              # whole label, not cut at 12 characters
    assert e["source_ref"].endswith("p.7 (printed)")


def test_a_four_digit_printed_label_fits():
    e = _evidence(_doc(1234))[0]
    assert e["page_label"] == "p.1234 (printed)" and e["printed_page"] == 1234


def test_evidence_without_a_printed_page_is_the_old_evidence_exactly():
    ev = _evidence(_doc(None))
    assert all("printed_page" not in e for e in ev)
    assert ev[0]["page_label"] == "p.9"
    # the printed run differs only by the new key and the label it already had (part 1): nothing else moves
    with_pp = copy.deepcopy(_evidence(_doc(7))[0])
    assert with_pp.pop("printed_page") == 7
    with_pp["page_label"] = "p.9"
    with_pp["source_ref"] = with_pp["source_ref"].replace("p.7 (printed)", "p.9")
    assert json.dumps(with_pp, sort_keys=False) == json.dumps(ev[0], sort_keys=False)


def test_old_fixture_evidence_is_unchanged():
    """The 2B fixture (no printed pages anywhere) gives no printed_page key on any evidence or unresolved item."""
    out = _result(copy.deepcopy(DOC_2B))
    assert out["groups"]
    for g in out["groups"]:
        assert all("printed_page" not in e for e in g["evidence"])
    assert all("printed_page" not in u for u in out["unresolved"])


def test_a_bad_printed_page_on_a_flat_fact_never_reaches_the_evidence():
    facts, _ = news_adapter.from_news_facts(_doc(None))
    for bad in (True, 0, "7", -3, 7.0):
        f = {**facts[0], "printed_page": bad}
        ev, _u, _i = rules.newspaper_evidence(f, lambda **kw: company_map.resolve(UNI, **kw))
        assert ev and all("printed_page" not in e for e in ev), bad


def test_dedup_stays_on_the_pdf_page():
    # same PDF page with and without the folio -> one piece of evidence; two PDF pages with one folio -> two
    assert [e["page"] for e in _evidence(_doc([7, None], page=[9, 9]))] == [9]
    assert sorted(e["page"] for e in _evidence(_doc([7, 7], page=[9, 10]))) == [9, 10]


# ---------------------------------------------------------------- unresolved groups (rules.unresolved_newspaper_groups)
def _unresolved(pages_printed):
    """Unresolved newspaper red flags about one company outside the universe, one per (pdf page, printed page)."""
    out = []
    for i, (page, pp) in enumerate(pages_printed):
        f = {"type": "default", "company": "Nowhere Airways Ltd", "paper": "ET", "page": page,
             "edition_date": "2026-12-07", "summary": "Nowhere Airways Ltd defaulted on a bond payment.",
             "id": f"ET-u-{i}", "copy_check_status": "PASS", "unresolved_reason": "no NSE symbol",
             "page_label": f"p.{pp} (printed)" if pp else f"p.{page}"}
        if pp:
            f["printed_page"] = pp
        _e, u, _i = rules.newspaper_evidence(f, lambda **kw: {"status": "unresolved", "how": "x"})
        out += u
    return out


def test_unresolved_item_keeps_the_printed_page_and_groups_stay_on_the_pdf_page():
    u = _unresolved([(9, 7)])
    assert u[0]["printed_page"] == 7 and u[0]["page"] == 9
    one = rules.unresolved_newspaper_groups(_unresolved([(9, 7), (9, None)]), NOW)
    assert [g["mentions"] for g in one] == [1]             # same PDF page = the same mention
    two = rules.unresolved_newspaper_groups(_unresolved([(9, 7), (10, 7)]), NOW)
    assert [g["mentions"] for g in two] == [2]             # a shared folio never merges two PDF pages
    assert "printed_page" not in _unresolved([(9, None)])[0]


def test_unresolved_groups_without_printed_pages_are_unchanged():
    a = rules.unresolved_newspaper_groups(_unresolved([(9, None), (10, None)]), NOW)
    b = rules.unresolved_newspaper_groups(_unresolved([(9, 7), (10, 8)]), NOW)
    for g in b:
        g["refs"] = [r.replace("p.7 (printed)", "p.9").replace("p.8 (printed)", "p.10") for r in g["refs"]]
    assert a == b                                           # the group rows themselves carry no new key


# ---------------------------------------------------------------- stock_news layer (engine/news/stock_layer.py)
SRC = {"paper": "ET", "date": "2026-12-18", "page": 9, "unit": "pdf_page", "printed_page": 7, "reader": "gemini"}
UNIVERSE = [{"symbol": "XLTD", "company_name": "X Ltd"}]


def _facts(src):
    s = dict(src)
    return {"kind": "newspaper_facts", "schema_version": "news-facts-1.1", "date": "2026-12-18",
            "generated_at_ist": "2026-12-18T10:05:00+05:30", "papers": [],
            "items": {
                "stock_calls": [{"id": "ET-p9-sc-1", "source": dict(s),
                                 "fact": {"action": "BUY", "company_text": "X Ltd", "horizon_text": "3 months",
                                          "expert_name": "A Analyst", "firm": "Y Broking", "summary": "Buy X Ltd."},
                                 "derived": {"resolution": {"nse_symbol": "XLTD"}}}],
                "company_news": [{"id": "ET-p9-cn-1", "source": dict(s),
                                  "fact": {"category": "results", "sentiment": "POSITIVE", "company_text": "X Ltd",
                                           "summary": "X Ltd profit up."},
                                  "derived": {"resolution": {"nse_symbol": "XLTD"}}}]}}


RF_ROWS = [{"symbol": "XLTD", "type": "default", "level": "SUSPECTED", "hard_event": False, "reasons": ["r"],
            "evidence": [{"source_kind": "newspaper", "source": "The Economic Times", "paper": "ET", "page": 9,
                          "printed_page": 7, "page_label": "p.7 (printed)", "edition_date": "2026-12-18",
                          "source_ref": "ET 2026-12-18 p.7 (printed)",
                          "published_ist": "2026-12-18T00:00:00+05:30"}]}]


def _layer(src, rf_rows=None):
    return stock_layer.build([_facts(src)], UNIVERSE, None, asof="2026-12-18", red_flag_rows=rf_rows or [])


def test_stock_layer_company_news_and_red_flag_refs_carry_the_printed_page():
    row = _layer(SRC, RF_ROWS)["symbols"]["XLTD"]
    cn = row["company_news"][0]
    assert (cn["page"], cn["printed_page"], cn["page_label"]) == (9, 7, "p.7 (printed)")
    ref = row["red_flags"][0]["evidence"][0]
    assert (ref["page"], ref["printed_page"]) == (9, 7)


def test_stock_layer_without_a_printed_page_is_unchanged():
    src = {k: v for k, v in SRC.items() if k != "printed_page"}
    rf = copy.deepcopy(RF_ROWS)
    del rf[0]["evidence"][0]["printed_page"]
    row = _layer(src, rf)["symbols"]["XLTD"]
    assert "printed_page" not in row["company_news"][0] and row["company_news"][0]["page_label"] == "p.9"
    assert "printed_page" not in row["red_flags"][0]["evidence"][0]
    for c in row["expert_calls"]:
        assert "printed_page" not in c
    # a text-route section's cut page is not a folio (OPS-08): no key
    txt = {"paper": "Mint", "date": "2026-12-18", "page": 16, "unit": "text_section", "printed_page": 7}
    assert "printed_page" not in _layer(txt)["symbols"]["XLTD"]["company_news"][0]


def test_stock_layer_expert_call_passes_a_printed_page_through_when_given():
    """themes.expert_rows does not carry printed_page yet (engine/news/themes.py is outside this item); a call row
    that has one keeps it, a row without one is copied exactly as before."""
    orig = stock_layer.themes.expert_rows

    def rows(docs, scorecard=None):
        out = orig(docs, scorecard=scorecard)
        return [{**r, "printed_page": 7} for r in out]
    stock_layer.themes.expert_rows = rows
    try:
        call = _layer(SRC)["symbols"]["XLTD"]["expert_calls"][0]
    finally:
        stock_layer.themes.expert_rows = orig
    assert (call["page"], call["printed_page"]) == (9, 7)


# ---------------------------------------------------------------- Today's list rows (engine/decision/todays_list.py)
def _section(src, rf_rows=None):
    return tl.stock_news_section(_layer(src, rf_rows), status="READ", mode="morning", edition="2026-12-18")


def test_stock_news_section_and_the_row_news_items_carry_the_printed_page():
    sec = _section(SRC, RF_ROWS)
    row = sec["symbols"]["XLTD"]
    cn = row["company_news"][0]
    assert (cn["page"], cn["printed_page"], cn["page_label"]) == (9, 7, "p.7 (printed)")
    row["expert_calls"][0]["printed_page"] = 7             # as it will be once themes carries it
    view = tl._news_view(row, [], "READ", "2026-12-18")
    by_kind = {i["kind"]: i for i in view["items"]}
    assert by_kind["COMPANY_NEWS"]["printed_page"] == 7
    assert by_kind["COMPANY_NEWS"]["page_label"] == "p.7 (printed)"
    assert by_kind["EXPERT_CALL"]["printed_page"] == 7


def test_compact_call_and_expert_called_rows_carry_a_printed_page():
    c = {"id": "ET-p9-sc-1", "call": "BUY", "paper": "ET", "page": 9, "page_label": "p.7 (printed)",
         "printed_page": 7, "date": "2026-12-18", "summary": "Buy X Ltd."}
    assert tl._compact_call(c)["printed_page"] == 7
    doc = {"experts_themes": {"experts": [{**tl._compact_call(c), "symbol": "XLTD"}]}}
    rows, total = tl.expert_called_rows(doc, rows_by={}, top_n=20, flags={}, exits={}, gblock=[], news_syms={},
                                        themes_by_symbol={}, overall="READ", edition="2026-12-18", doc_news={},
                                        news={})
    assert total == 1 and rows[0]["calls"][0]["printed_page"] == 7


def test_list_rows_without_a_printed_page_are_byte_identical():
    src = {k: v for k, v in SRC.items() if k != "printed_page"}
    rf = copy.deepcopy(RF_ROWS)
    del rf[0]["evidence"][0]["printed_page"]
    sec = _section(src, rf)
    text = json.dumps(sec)
    assert "printed_page" not in text
    row = sec["symbols"]["XLTD"]
    assert "printed_page" not in json.dumps(tl._news_view(row, [], "READ", "2026-12-18"))
    c = {"id": "x", "call": "BUY", "paper": "ET", "page": 9, "page_label": "p.9", "date": "2026-12-18"}
    assert list(tl._compact_call(c)) == ["id", "action", "call", "expert", "firm", "source_id", "target",
                                         "stop_loss", "paper", "paper_name", "page", "page_label", "date",
                                         "summary", "scorecard"]
    for bad in (None, True, 0, "7"):
        assert "printed_page" not in tl._compact_call({**c, "printed_page": bad}), bad


# ---------------------------------------------------------------- validator (engine/validate_latest_json.py)
def test_validator_accepts_printed_page_on_evidence_and_list_rows():
    """The site's 2.1 sample with printed_page added to red-flag evidence, stock_news rows and the Today's list row
    news items still passes the validator and the website contract (page_label kept as it was)."""
    d = json.loads((ENGINE.parent / "website" / "data" / "sample_latest_2_1.json").read_text(encoding="utf-8"))
    assert [e for e in v.validate(d, "2.1") if e.startswith("FAIL")] == []
    n = 0
    for row in d.get("red_flags") or []:
        for e in row.get("evidence") or []:
            if e.get("source_kind") == "newspaper":
                e["printed_page"] = 7
                n += 1
    for srow in ((d.get("stock_news") or {}).get("symbols") or {}).values():
        for x in (srow.get("company_news") or []) + (srow.get("expert_calls") or []):
            x["printed_page"] = 7
            n += 1
    tlist = d.get("todays_list") or {}
    for r in (tlist.get("buy") or []) + (tlist.get("watch") or []) + (tlist.get("expert_called") or []):
        for i in (r.get("news") or {}).get("items") or []:
            i["printed_page"] = 7
            n += 1
        for c in r.get("calls") or []:
            c["printed_page"] = 7
            n += 1
    assert n >= 3
    tlist["list_hash"] = tl.recompute_hash(tlist)          # the hash covers the rows: a printed page is content
    assert [e for e in v.validate(d, "2.1") if e.startswith("FAIL")] == []
