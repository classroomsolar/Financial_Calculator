"""G054 / D45 (B0a, 13 Dec 2026): the one-time IIMA four-factor download is kept byte-exact with its source record.

Research data only - no engine code reads it yet (D44 family runs, F2). The manifest names the source URL, the
fetch date, the SHA-256 taken from IIMA's server at fetch time, and the citation IIMA asks for.
"""
import hashlib
import json
from pathlib import Path

DIR = Path(__file__).resolve().parents[1] / "config" / "research" / "iima_four_factors_2025-12"


def _manifest():
    return json.loads((DIR / "manifest.json").read_text(encoding="utf-8"))


def test_iima_files_match_manifest_sha256():
    m = _manifest()
    assert len(m["files"]) == 3
    for f in m["files"]:
        data = (DIR / f["name"]).read_bytes()
        assert len(data) == f["bytes"], f["name"]
        assert hashlib.sha256(data).hexdigest() == f["sha256"], f["name"]
        assert f["source_url"].startswith("https://faculty.iima.ac.in/iffm/Indian-Fama-French-Momentum/DATA/")


def test_iima_manifest_has_citation_terms_and_research_only_use():
    m = _manifest()
    assert "Agarwalla" in m["citation"] and "2013" in m["citation"]
    assert m["fetched_on_ist"].startswith("2026-12-13")
    assert m["use"] == "research_only"
    assert m["terms_checked"]
    for f in m["files"]:
        header = (DIR / f["name"]).read_text(encoding="utf-8").splitlines()[0]
        assert header == "Date,SMB,HML,WML,MF,RF"
