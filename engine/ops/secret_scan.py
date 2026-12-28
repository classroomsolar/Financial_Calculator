"""Batch O, step O.6 (audit A1 left-over): privacy and secret scanner for CI - own regexes, stdlib only, no licence,
no paid action. Scans every file git tracks (or the paths given) and fails (exit 1) on:

  everywhere (code, docs, data):
    GITHUB_TOKEN      ghp_ / gho_ / ghu_ / ghs_ / ghr_ + 36 or more characters, github_pat_ + 50 or more
    PRIVATE_KEY       a "-----BEGIN ... PRIVATE KEY-----" block
    AWS_KEY_ID        AKIA / ASIA + 16 capitals or digits
    GOOGLE_API_KEY    AIza + 35 characters
    GENERIC_API_KEY   api_key / apikey / secret_key / access_token / client_secret / private_token = a value of 24 or
                      more key characters (quotes optional)
  in data files (.json .jsonl .csv .txt .tsv .xml) outside the test folders:
    PAN               [A-Z]{5}[0-9]{4}[A-Z] (an Indian PAN)
    PAN_ANY_CASE      the same with a small letter in it; not inside a link or a backtest report name, see NOT_PAN
    AADHAAR_LIKE      12 digits in three groups of 4 split by a space or hyphen (not three year-like groups; not
                      inside a published ledger hash or a complete UUID, see GROUPED_SHA, UUID)
  in website/data (published on the site):
    EMAIL             an e-mail address (example.invalid / example.com / users.noreply.github.com excepted)

ALLOW lists the known, reviewed exceptions (a path glob + rule + reason); keep it short. Lines with the marker
`secret-scan: allow` are skipped too (for a regex or a documented fake value in code; never for data).

CLI:  python engine/ops/secret_scan.py [paths ...]      -> prints findings (value masked), exit 1 if any
"""
from __future__ import annotations

import fnmatch
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
MAX_BYTES = 8 * 1024 * 1024
DATA_EXT = {".json", ".jsonl", ".csv", ".txt", ".tsv", ".xml"}
TEST_DIRS = ("engine/tests/", "website/tests/")
ALLOW_MARK = "secret-scan: allow"
EMAIL_OK = ("example.invalid", "example.com", "users.noreply.github.com")

RULES_ALL = {
    "GITHUB_TOKEN": re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{50,})\b"),
    "PRIVATE_KEY": re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP |ENCRYPTED )?PRIVATE KEY(?: BLOCK)?-----"),
    "AWS_KEY_ID": re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    "GOOGLE_API_KEY": re.compile(r"\bAIza[0-9A-Za-z_\-]{35}\b"),
    "GENERIC_API_KEY": re.compile(r"(?i)\b(?:api[_-]?key|secret[_-]?key|access[_-]?token|client[_-]?secret|"
                                  r"private[_-]?token)\b[\"']?\s*[:=]\s*[\"']?([A-Za-z0-9_\-+/=]{24,})"),
}
RULES_DATA = {
    "PAN": re.compile(r"(?<![A-Za-z0-9])[A-Z]{5}[0-9]{4}[A-Z](?![A-Za-z0-9])"),
    "PAN_ANY_CASE": re.compile(r"(?<![A-Za-z0-9])(?=[A-Z0-9]*[a-z])[A-Za-z]{5}[0-9]{4}[A-Za-z](?![A-Za-z0-9])"),   # AS-81
    "AADHAAR_LIKE": re.compile(r"(?<!\d)(?<!\d\.)(?!(?:(?:19|20)\d\d[\s-]?){3}(?!\d|\.\d))"
                               r"\d{4}[ -]\d{4}[ -]\d{4}(?!\d|\.\d)"),        # 08-5: a full stop ends the number
}
# latest.json publishes SHA-256 heads as 16 groups of 4 hex characters (decision/ledger.py grouped()). Three all-digit
# groups in a row happen by chance in about 4% of hashes, so a list with 14 of them failed this scan about every second
# evening (21 Dec 2026). Only the exact, complete format is taken out, and only for AADHAAR_LIKE.
GROUPED_SHA = re.compile(r"(?<![0-9A-Za-z-])(?:[0-9a-f]{4}-){15}[0-9a-f]{4}(?![0-9A-Za-z-])")
# The same accident in a news link: a complete UUID (FT article ids) whose three middle groups are all digits.
UUID = re.compile(r"(?<![0-9A-Za-z-])[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}(?![0-9A-Za-z-])")
# AS-81: taken out for PAN_ANY_CASE only. News links, as in validate_latest_json.py, and the 10-hex-digit part of a backtest
# report name. Audit #2 C5: a regulator's link is searched like any other text (SEBI's recovery links hold a PAN, D174).
# audit #3 C5: in any letter case, with the closing dot of a full host name, and with JSON's escaped slash.
# audit #4 C8: a link that names a regulator's host anywhere stays in the search (user@ before it, "%2e" for a dot, a second link
# behind ";" or in "?to="), so the host is not parsed here.
NOT_PAN = re.compile(r"(?i:https?:\\?/\\?/(?![^\s\"'<>,]*(?:sebi|rbi|ibbi)(?:\.|%2e)(?:gov|org)(?:\.|%2e)in)[^\s\"'<>,]+)|"
                     r"backtest_\d{4}-\d{2}-\d{2}_[0-9a-f]{10}_[0-9a-f]{8}")
RULE_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+)")

# (path glob, rule, reason) - reviewed exceptions only
ALLOW = (
    ("engine/ops/secret_scan.py", "*", "the scanner's own patterns"),
)


def tracked_files(repo: Path = REPO) -> list[str]:
    out = subprocess.run(["git", "-C", str(repo), "ls-files", "-z"], capture_output=True, check=True).stdout
    return [p for p in out.decode("utf-8", "replace").split("\0") if p]


def _allowed(rel: str, rule: str) -> bool:
    return any(fnmatch.fnmatch(rel, g) and (r == "*" or r == rule) for g, r, _ in ALLOW)


def _mask(s: str) -> str:
    return s[:4] + "*" * max(0, min(len(s) - 6, 20)) + s[-2:] if len(s) > 8 else "*" * len(s)


def scan_text(rel: str, text: str) -> list[dict]:
    rel = rel.replace("\\", "/")
    ext = Path(rel).suffix.lower()
    is_test = rel.startswith(TEST_DIRS)
    rules = dict(RULES_ALL)
    if ext in DATA_EXT and not is_test:
        rules.update(RULES_DATA)
    site_data = rel.startswith("website/data/")
    found = []
    for n, line in enumerate(text.splitlines(), 1):
        if ALLOW_MARK in line and ext not in DATA_EXT:
            continue
        for name, rx in rules.items():
            text_line = UUID.sub("<uuid>", GROUPED_SHA.sub("<sha256>", line)) if name == "AADHAAR_LIKE" else \
                NOT_PAN.sub("<link>", line) if name == "PAN_ANY_CASE" else line
            for m in rx.finditer(text_line):
                if not _allowed(rel, name):
                    found.append({"file": rel, "line": n, "rule": name, "match": _mask(m.group(0))})
        if site_data:
            for m in RULE_EMAIL.finditer(line):
                dom = m.group(1).lower()
                if not any(dom == d or dom.endswith("." + d) for d in EMAIL_OK) and not _allowed(rel, "EMAIL"):
                    found.append({"file": rel, "line": n, "rule": "EMAIL", "match": _mask(m.group(0))})
    return found


def scan_paths(paths, root: Path = REPO) -> list[dict]:
    found = []
    for rel in paths:
        p = Path(rel) if Path(rel).is_absolute() else root / rel
        try:
            if not p.is_file() or p.stat().st_size > MAX_BYTES:
                continue
            data = p.read_bytes()
        except OSError:
            continue
        if b"\0" in data[:8192]:
            continue                                         # binary
        try:
            name = str(p.relative_to(root))
        except ValueError:
            name = str(rel)
        found += scan_text(name, data.decode("utf-8", "replace"))
    return found


def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    root = REPO
    paths = args or tracked_files(root)
    found = scan_paths(paths, root)
    for f in found:
        print(f"SECRET-SCAN {f['rule']}: {f['file']}:{f['line']} {f['match']}")
    print(f"secret scan: {len(paths)} file(s), {len(found)} finding(s) -> {'FAIL' if found else 'PASS'}")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
