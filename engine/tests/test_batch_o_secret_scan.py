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
