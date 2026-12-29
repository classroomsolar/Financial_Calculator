"""Batch O, step O.6: the privacy/secret scanner. Planted fake keys and a fake PAN in temp files fail it; the real
repo passes; it runs in CI (.github/workflows/ci.yml). The fake values are built at run time, never written in a
tracked file."""
import sys
from pathlib import Path

import pytest

ENGINE = Path(__file__).resolve().parents[1]
REPO = ENGINE.parent
sys.path.insert(0, str(ENGINE))
from ops import secret_scan as sc  # noqa: E402

FAKE = {
    "GITHUB_TOKEN": "ghp_" + "Ab1" * 12,
    "GITHUB_TOKEN_PAT": "github_pat_" + "11ABCDEFG0" * 6,
    "PRIVATE_KEY": "-----BEGIN " + "RSA PRIVATE KEY-----",
    "AWS_KEY_ID": "AKIA" + "ABCDEFGHIJKLMNOP",
    "GENERIC_API_KEY": "api_key = '" + "x9Y8z7W6" * 4 + "'",
}


def plant(tmp_path, rel, text):
    p = tmp_path / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return rel


@pytest.mark.parametrize("name", sorted(FAKE))
def test_a_planted_key_fails_the_scan(tmp_path, name):
    rel = plant(tmp_path, "engine/some_module.py", f"x = 1\nvalue = \"{FAKE[name]}\"\n")
    found = sc.scan_paths([rel], tmp_path)
    assert found and found[0]["rule"] == name.replace("_PAT", "") and found[0]["line"] == 2
    assert FAKE[name] not in found[0]["match"]                              # printed masked


def test_a_planted_pan_and_aadhaar_in_a_data_file_fail(tmp_path):
    pan = "ABCDE" + "1234" + "F"
    aadhaar = " ".join(["2345", "6789", "0123"])
    rel = plant(tmp_path, "engine/config/some.json", '{"owner_id": "%s", "uid": "%s"}\n' % (pan, aadhaar))
    rules = sorted(f["rule"] for f in sc.scan_paths([rel], tmp_path))
    assert rules == ["AADHAAR_LIKE", "PAN"]
    assert sc.main([str(tmp_path / rel)]) == 1


def test_as81_a_pan_in_lower_or_mixed_case_is_found(tmp_path):
    pan = "ABCDE" + "1234" + "F"                                            # SYNTHETIC
    for p in (pan.lower(), pan.capitalize(), pan[:9] + "f"):
        for text in ('{"owner_id": "%s"}', '{"note": "pan_%s-x"}', '{"note": "PAN:%s https://example.com/a"}'):
            rel = plant(tmp_path, "engine/config/some.json", text % p + "\n")
            assert [f["rule"] for f in sc.scan_paths([rel], tmp_path)] == ["PAN_ANY_CASE"], text % p
    rel = plant(tmp_path, "engine/config/some.json", '{"owner_id": "%s"}\n' % pan)
    assert [f["rule"] for f in sc.scan_paths([rel], tmp_path)] == ["PAN"]    # capitals: reported once, as before


def test_as81_no_new_false_alarm(tmp_path):
    """Not a PAN: a longer id, and the hash part of a backtest report name. Inside a news link only capitals count, as in
    validate_latest_json.py; a regulator's link is searched like any text (D174, audit #2 C5)."""
    low = "abcde" + "1234" + "f"
    for text in ("x%s", "%s0", "https://news.example/x/defaulter-%s-in-the-matter_1.html",
                 "backtest_2026-12-11_%s_84e73b67_g252.json"):
        rel = plant(tmp_path, "website/data/l.json", '{"v": "%s"}\n' % (text % low))
        assert sc.scan_paths([rel], tmp_path) == [], text
    rel = plant(tmp_path, "website/data/l.json", '{"v": "https://www.sebi.gov.in/x/pan-%s-in_1.html"}\n' % low.upper())
    assert [f["rule"] for f in sc.scan_paths([rel], tmp_path)] == ["PAN"]


def test_a_grouped_ledger_hash_is_never_an_aadhaar_number(tmp_path):
    """21 Dec 2026: two sub-ledger hashes of latest.json held three all-digit groups in a row and failed CI on main."""
    import hashlib
    import json
    from decision import ledger
    shas = [ledger.grouped(hashlib.sha256(str(i).encode()).hexdigest()) for i in range(3000)]
    hit = [x for x in shas if sc.RULES_DATA["AADHAAR_LIKE"].search(x)]
    assert len(hit) > 50                                    # the case is real: the bare pattern does match them
    rel = plant(tmp_path, "website/data/h.json", json.dumps({"heads": shas}))
    assert sc.scan_paths([rel], tmp_path) == []
    # a real number next to a hash, or a hash-like text of another length, is still found
    uid = "-".join(["2345", "6789", "0123"])
    for text in (f'{{"a": "{hit[0]}", "uid": "{uid}"}}', f'{{"uid": "{uid}-4567"}}', f'{{"x": "{hit[0]}-{uid}"}}'):
        r = plant(tmp_path, "website/data/i.json", text)
        assert [f["rule"] for f in sc.scan_paths([r], tmp_path)][:1] == ["AADHAAR_LIKE"], text


def test_a_uuid_in_a_news_link_is_not_an_aadhaar_number(tmp_path):
    link = "https://news.example/content/" + "-".join(["a1b2c3d4", "2345", "4789", "9123", "0a1b2c3d4e5f"])
    assert sc.RULES_DATA["AADHAAR_LIKE"].search(link)
    rel = plant(tmp_path, "website/data/j.json", '{"link": "%s"}' % link)
    assert sc.scan_paths([rel], tmp_path) == []
    cut = "-".join(["a1b2c3d4", "2345", "4789", "9123"])               # not a complete UUID: still found
    rel = plant(tmp_path, "website/data/k.json", '{"x": "%s"}' % cut)
    assert [f["rule"] for f in sc.scan_paths([rel], tmp_path)] == ["AADHAAR_LIKE"]


def test_an_email_in_website_data_fails_but_test_fixtures_and_dates_pass(tmp_path):
    rel = plant(tmp_path, "website/data/x.json", '{"contact": "%s"}\n' % ("someone" + "@" + "gmail.com"))
    assert [f["rule"] for f in sc.scan_paths([rel], tmp_path)] == ["EMAIL"]
    ok = plant(tmp_path, "website/data/y.json", '{"bot": "daily-run-bot@users.noreply.github.com", '
                                                '"d": "2026 2027 2028", "x": "a@example.invalid"}\n')
    assert sc.scan_paths([ok], tmp_path) == []
    # test folders may hold PAN-shaped fixtures (validator tests); tokens are still caught there
    pan = "ABCDE" + "1234" + "F"
    t = plant(tmp_path, "engine/tests/fixtures/f.json", '{"pan": "%s"}\n' % pan)
    assert sc.scan_paths([t], tmp_path) == []
    t2 = plant(tmp_path, "engine/tests/fixtures/g.json", '{"t": "%s"}\n' % FAKE["GITHUB_TOKEN"])
    assert [f["rule"] for f in sc.scan_paths([t2], tmp_path)] == ["GITHUB_TOKEN"]


def test_ordinary_code_is_not_flagged(tmp_path):
    rel = plant(tmp_path, ".github/workflows/x.yml",
                "env:\n  GH_TOKEN: ${{ github.token }}\n  TOKEN: ${{ github.token }}\n"
                "run: python -c 'print(1)'  # access_token = ${{ secrets.NONE }}\n")
    assert sc.scan_paths([rel], tmp_path) == []


def test_the_real_repo_passes():
    assert sc.main([]) == 0


def test_ci_runs_the_scanner():
    ci = (REPO / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    test_job = ci.split("\n  test:\n")[1].split("\n  log:\n")[0]
    assert "python engine/ops/secret_scan.py" in test_job
    assert "secrets." not in ci


# ---------------------------------------------------------------- audit 08-5 and 02-8: the same number, however it ends
ACC, MOB, UID = "1234" + "5678" + "9012", ("98765", "43210"), ("2345", "6789", "0123")      # made up, joined here
PLANTED = [f"account {ACC}", f"folio {ACC[:10]}", f"call +91 {MOB[0]} {MOB[1]}", f"call {MOB[0]}-{MOB[1]}",
           "id " + " ".join(UID), "id " + "-".join(UID)]
UPI = ["name.sur" + "@okhdfcbank", "98765x" + "@ybl", "shop" + "@paytm"]


@pytest.mark.parametrize("text", UPI)
def test_a_upi_id_is_removed_and_refused(text):
    import validate_latest_json as V
    from decision import latest21
    errors = []
    V._walk({"note": "pay " + text}, "", errors)
    assert errors and latest21.sanitize({"note": "pay " + text + "."})["note"] == "pay [removed]."


@pytest.mark.parametrize("end", ["", ".", ",", ")", ". Then", "!"])
@pytest.mark.parametrize("text", PLANTED)
def test_a_private_number_is_caught_however_the_sentence_ends(tmp_path, text, end):
    import validate_latest_json as V
    from decision import latest21
    errors = []
    V._walk({"note": text + end}, "", errors)
    assert errors, "the validator let it through"
    clean = latest21.sanitize({"note": text + end})["note"]
    assert "[removed]" in clean and not any(p in clean for p in (ACC[:10], MOB[1], UID[2]))
    if text.startswith("id "):
        rel = plant(tmp_path, "website/data/z.json", '{"x": "%s"}' % (text + end))
        assert [f["rule"] for f in sc.scan_paths([rel], tmp_path)] == ["AADHAAR_LIKE"]


@pytest.mark.parametrize("digits", [18, 19, 24, 40])
def test_as34_a_number_of_19_or_more_digits_is_refused_and_removed(digits):
    """AS-34: the pattern stopped at 18 digits, so a longer number passed the privacy check."""
    import validate_latest_json as V
    from decision import latest21
    num = ("1234567890" * 4)[:digits]                            # made up
    for doc in ({"note": f"account {num}"}, {"note": f"account {num}."}, {num: "x"}):
        errors = []
        V._walk(doc, "", errors)
        assert len(errors) == 1 and "long digit run" in errors[0], (doc, errors)
    assert latest21.sanitize({"note": f"account {num}."})["note"] == "account [removed]."


def test_as34_long_decimals_hashes_and_links_with_ids_stay_allowed():
    import hashlib
    import validate_latest_json as V
    from decision import latest21
    sha = hashlib.sha256(b"as34").hexdigest()
    for text in ("0.1234567890123456789", "12345678901234567890.55", "-0.12345678901234567890123", f"sha256:{sha}",
                 "https://x.example/a/1234567890123456789012"):
        errors = []
        V._walk({"note": text, "value": 0.1234567890123456789}, "", errors)
        assert errors == [] and latest21.sanitize({"note": text})["note"] == text, text


def test_decimals_ranges_years_hashes_and_links_stay_allowed(tmp_path):
    import validate_latest_json as V
    from decision import latest21
    sha = "-".join(["2345", "6789", "0123"] + ["ab12"] * 13)
    for text in ("ratio 1234567890.55", "0.123456789", "Sensex call 82000-85000", "analyst call: Nifty 26000-26500",
                 "FY 2024 2025 2026.", "2024-2025-2026", f"head {sha}", "Rs 1,45,000 crore", "you hold the units",
                 "Modi@UNGA: what he said", "Budget@2027",
                 "https://x.example/a/" + ACC):
        errors = []
        V._walk({"note": text}, "", errors)
        assert errors == [], text
        assert text == f"head {sha}" or latest21.sanitize({"note": text})["note"] == text
        rel = plant(tmp_path, "website/data/z.json", '{"x": "%s"}' % text)
        assert sc.scan_paths([rel], tmp_path) == [], text
