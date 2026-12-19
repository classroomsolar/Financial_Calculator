"""G262 part 3 (D141 (2), GR-4 prerequisite): the website contract accepts the Gemini reader's printed page label.

Before this change every `page_label` pattern of website/data/contract_latest_2_1.json was `^(p|sec)\\.\\d{1,4}$`,
while the validator's `_PAGE_LABEL` and engine/decision/newsfeed.PAGE_LABEL_PATTERN accept `p.N (printed)` too, so
the first Gemini facts file with a printed page would have turned the morning run red (FAIL contract). Now:
* the contract's 13 page_label patterns accept exactly the same labels as the validator and newsfeed (one pattern,
  written by website/tests/make_contract_sections.py);
* every contract object with a page_label also describes the optional `printed_page` (whole number >= 1 or null);
* engine/redflags/output.py keeps printed_page and page_label on red-flag evidence (and on unresolved items), so the
  printed page reaches latest.json red_flags[] evidence; an evidence item without them is exactly as before;
* engine/news/themes.py sets printed_page on expert calls and theme mentions when the source has one.
Offline; synthetic data only."""
import copy
import json
import re
import subprocess
import sys
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
ROOT = ENGINE.parent
sys.path.insert(0, str(ENGINE))
import validate_latest_json as v  # noqa: E402
from decision import newsfeed  # noqa: E402
from decision import todays_list as tl  # noqa: E402
from news import themes  # noqa: E402
from redflags import output  # noqa: E402

CONTRACT = ROOT / "website" / "data" / "contract_latest_2_1.json"
SAMPLE = ROOT / "website" / "data" / "sample_latest_2_1.json"

GOOD = ["p.7", "p.14", "p.1234", "sec.16", "sec.1", "p.7 (printed)", "p.1234 (printed)"]
BAD = ["p.7 printed", "page 7", "p.12345", "p.7 (Printed)", "p.7  (printed)", "sec.7 (printed)", "p.7(printed)",
       "p.", "(printed)", "", "P.7", "p.7 (printed) ", " p.7", "p.12345 (printed)", "sec.16x"]


def _contract():
    return json.loads(CONTRACT.read_text(encoding="utf-8"))


def _label_objects(node, path=()):
    """-> [(path, object schema)] of every contract object schema whose properties have a page_label."""
    out = []
    if isinstance(node, dict):
        props = node.get("properties")
        if isinstance(props, dict) and "page_label" in props:
            out.append(("/".join(path), node))
        for k, val in node.items():
            out += _label_objects(val, path + (k,))
    elif isinstance(node, list):
        for i, val in enumerate(node):
            out += _label_objects(val, path + (str(i),))
    return out


# ---------------------------------------------------------------- the contract
def test_all_contract_page_label_patterns_accept_the_printed_label_and_agree_with_the_validator_and_newsfeed():
    objs = _label_objects(_contract())
    assert len(objs) == 13, [p for p, _ in objs]
    patterns = {o["properties"]["page_label"]["pattern"] for _, o in objs}
    assert len(patterns) == 1, patterns                    # one pattern everywhere
    pat = patterns.pop()
    news_re = re.compile(newsfeed.PAGE_LABEL_PATTERN)
    for lab in GOOD + BAD:
        by_contract = re.search(pat, lab) is not None      # engine/jsonschema_lite uses re.search, as JS does
        by_validator = v._PAGE_LABEL.fullmatch(lab) is not None
        by_newsfeed = news_re.fullmatch(lab) is not None
        assert by_contract == by_validator == by_newsfeed == (lab in GOOD), (lab, by_contract, by_validator,
                                                                               by_newsfeed)


# red_flags[] evidence allows printed_page (no additionalProperties: false; the whole-file tests below prove it) but
# does not list it yet: its property set is pinned by test_website_v4.py::test_contract_c1_c2_c3_alignment.
NOT_DESCRIBED_YET: set = set()          # lead fix: red_flags[] evidence now describes printed_page too


def test_every_contract_object_with_a_page_label_describes_an_optional_printed_page():
    for path, o in _label_objects(_contract()):
        if path in NOT_DESCRIBED_YET:
            assert "printed_page" not in o["properties"] and o.get("additionalProperties") is None, path
            continue
        pp = o["properties"].get("printed_page")
        assert pp is not None, path
        assert pp["type"] == ["integer", "null"] and pp.get("minimum") == 1, path
        assert "printed_page" not in (o.get("required") or []), path       # optional: old files still validate
        assert pp.get("description"), path


def test_the_contract_generator_is_up_to_date():
    r = subprocess.run([sys.executable, str(ROOT / "website" / "tests" / "make_contract_sections.py"), "--check"],
                       capture_output=True, text=True, cwd=ROOT)
    assert r.returncode == 0, r.stdout + r.stderr


# ---------------------------------------------------------------- a whole latest.json (validator + contract)
def _with_label(label, printed=7):
    """The site's 2.1 sample with `label` (and printed_page) on a newspaper_views row, the newspaper red-flag
    evidence, a stock_news row and the Today's list source lines (row news items and expert-called calls)."""
    d = json.loads(SAMPLE.read_text(encoding="utf-8"))
    extra = {"page_label": label, **({"printed_page": printed} if printed is not None else {})}
    d["newspaper_views"][0].update(extra)
    n_ev = 0
    for row in d.get("red_flags") or []:
        for e in row.get("evidence") or []:
            if e.get("source_kind") == "newspaper":
                e.update(extra)
                n_ev += 1
    for srow in ((d.get("stock_news") or {}).get("symbols") or {}).values():
        for x in (srow.get("company_news") or []) + (srow.get("expert_calls") or []):
            x.update(extra)
    tlist = d["todays_list"]
    n_tl = 0
    for r in (tlist.get("buy") or []) + (tlist.get("watch") or []) + (tlist.get("expert_called") or []):
        for i in (r.get("news") or {}).get("items") or []:
            i.update(extra)
            n_tl += 1
        for c in r.get("calls") or []:
            c.update(extra)
            n_tl += 1
    assert n_ev >= 1 and n_tl >= 1
    tlist["list_hash"] = tl.recompute_hash(tlist)          # the hash covers the rows
    return d


def _fails(d):
    return [e for e in v.validate(d, "2.1") if e.startswith("FAIL")]


def test_the_printed_label_and_printed_page_validate_everywhere():
    assert _fails(json.loads(SAMPLE.read_text(encoding="utf-8"))) == []
    assert _fails(_with_label("p.7 (printed)")) == []


def test_a_printed_label_without_printed_page_validates():
    assert _fails(_with_label("p.7 (printed)", printed=None)) == []


def test_bad_page_labels_still_fail():
    for bad in ("p.7 printed", "page 7"):
        errs = _fails(_with_label(bad))
        assert any("newspaper_views" in e and "page_label" in e for e in errs), (bad, errs)
        assert any("red_flags" in e and "page_label" in e for e in errs), (bad, errs)


def test_a_bad_printed_page_fails_the_contract_type():
    for bad in ("7", 7.5, True):
        d = _with_label("p.7 (printed)")
        d["newspaper_views"][0]["printed_page"] = bad
        assert any("printed_page" in e for e in _fails(d)), bad


# ---------------------------------------------------------------- engine/redflags/output.py
EV = {"source": "Financial Express", "source_kind": "newspaper", "paper": "FE", "page": 9,
      "edition_date": "2026-12-08", "source_ref": "FE 2026-12-08 p.7 (printed)", "link": None,
      "published_ist": "2026-12-08T07:00:00+05:30", "company": "Syn Alpha", "summary": "x", "id": "FE-p9-1"}


def test_evidence_out_keeps_the_printed_page_and_the_page_label():
    out = output._evidence_out({**EV, "page_label": "p.7 (printed)", "printed_page": 7})
    assert out["printed_page"] == 7 and out["page_label"] == "p.7 (printed)" and out["page"] == 9


def test_evidence_out_without_them_is_unchanged():
    out = output._evidence_out(dict(EV))
    assert "printed_page" not in out and "page_label" not in out
    assert out == {k: EV[k] for k in ("source", "source_kind", "published_ist", "paper", "page", "edition_date",
                                      "source_ref")}


def test_trim_keeps_the_printed_page_on_unresolved_items():
    u = {**EV, "page_label": "p.7 (printed)", "printed_page": 7, "reason": "no NSE symbol"}
    out = output._trim(u)
    assert out["printed_page"] == 7 and out["page_label"] == "p.7 (printed)"
    plain = output._trim({**EV, "reason": "no NSE symbol"})
    assert "printed_page" not in plain and "page_label" not in plain


# ---------------------------------------------------------------- engine/news/themes.py
def _facts(printed):
    src = {"paper": "ET", "page": 9, "unit": "pdf_page", "date": "2026-12-08"}
    if printed is not None:
        src["printed_page"] = printed
    return {"kind": "newspaper_facts", "date": "2026-12-08", "papers": [{"paper": "ET", "status": "READ"}],
            "items": {"stock_calls": [{"id": "ET-p9-call-1", "source": dict(src),
                                       "fact": {"company_text": "Syn Alpha", "action": "BUY", "expert_name": "A",
                                                "firm": "F", "summary": "s"},
                                       "derived": {"resolution": {"nse_symbol": "SYN_ALPHA", "status": "RESOLVED"}}}],
                      "views": [{"id": "ET-p9-view-1", "source": dict(src),
                                 "fact": {"subject_text": "banks", "stance": "POSITIVE", "kind": "SECTOR",
                                          "summary": "s"}}]}}


def _theme_map():
    return themes.load_theme_map()            # the repo's theme map ('banks' names a theme)


def test_themes_expert_rows_and_theme_mentions_carry_the_printed_page():
    rows = themes.expert_rows([_facts(7)])
    assert rows[0]["printed_page"] == 7 and rows[0]["page"] == 9 and rows[0]["page_label"] == "p.7 (printed)"
    tm = _theme_map()
    ments = themes.theme_mentions([_facts(7)], tm)
    assert ments and all(m["printed_page"] == 7 and m["page"] == 9 for m in ments)


def test_themes_without_a_printed_page_are_unchanged():
    rows = themes.expert_rows([_facts(None)])
    assert "printed_page" not in rows[0] and rows[0]["page_label"] == "p.9"
    ments = themes.theme_mentions([_facts(None)], _theme_map())
    assert ments and all("printed_page" not in m for m in ments)
    for bad in (0, True, "7"):
        assert "printed_page" not in themes.expert_rows([_facts(bad)])[0], bad


def test_a_text_route_section_never_gets_a_printed_page():
    doc = _facts(7)
    for key in ("stock_calls", "views"):
        doc["items"][key][0]["source"]["unit"] = "text_section"
    assert "printed_page" not in themes.expert_rows([copy.deepcopy(doc)])[0]


def test_the_printed_page_reaches_latest_json_red_flags_evidence():
    """A newspaper-only SUSPECTED group with a printed page goes through output.build_document, redfeed.clean_doc and
    redfeed.rows_for_latest (the latest.json red_flags[] path) with printed_page and page_label on its evidence."""
    import datetime as dt
    from decision import redfeed
    from redflags import sources
    now = dt.datetime(2026, 12, 8, 10, 0, tzinfo=sources.IST)

    def run(ev):
        group = {"symbol": "SYN_ALPHA", "type": "auditor_resignation", "level": "SUSPECTED", "hard_event": False,
                 "reasons": ["one paper"], "evidence": [ev]}
        result = {"groups": [group], "counts": {}, "unresolved": [], "ignored": []}
        doc = output.build_document(result, now=now, cfg={"newspaper_link_mode": "nse_quote",
                                                          "nse_quote_url_pattern": "https://x.invalid/{symbol}"},
                                    source_status={}, universe_info={})
        cleaned, _ = redfeed.clean_doc(doc)
        return redfeed.rows_for_latest(cleaned)[0]["evidence"][0]

    ev = run({**EV, "page_label": "p.7 (printed)", "printed_page": 7})
    assert ev["printed_page"] == 7 and ev["page_label"] == "p.7 (printed)" and ev["page"] == 9
    plain = run(dict(EV))
    assert "printed_page" not in plain and "page_label" not in plain and plain["page"] == 9
