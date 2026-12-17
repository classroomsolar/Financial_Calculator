"""OH-1 (G097, PLAN-6 / OPS-20): every `uses:` in a workflow or composite action is pinned to a full 40-character
commit SHA with the tag as a comment (`actions/checkout@<sha> # v7`). A tag can be moved by its owner; a SHA cannot.
Plain text scan (no PyYAML), so it also runs on a local machine. Dependabot (monthly) keeps the SHAs current."""
import re
from pathlib import Path

GH = Path(__file__).resolve().parents[2] / ".github"
USES = re.compile(r"^\s*(?:-\s+)?uses:\s*(\S+)(.*)$")
PINNED = re.compile(r"^[\w.-]+/[\w./-]+@[0-9a-f]{40}$")
TAG_COMMENT = re.compile(r"^\s+#\s*v\d[\w.-]*\s*$")


def _files():
    return sorted(list((GH / "workflows").glob("*.yml")) + list((GH / "actions").glob("**/action.y*ml")))


def test_every_uses_is_a_full_sha_with_tag_comment():
    bad, seen = [], 0
    for path in _files():
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            m = USES.match(line)
            if not m or m.group(1).startswith("./"):        # local actions are in this repo: nothing to pin
                continue
            seen += 1
            if not PINNED.match(m.group(1)) or not TAG_COMMENT.match(m.group(2)):
                bad.append(f"{path.name}:{n}: {line.strip()}")
    assert seen >= 40, f"scan found only {seen} uses: lines - the scan itself is broken"
    assert not bad, "unpinned uses: (pin to the 40-char SHA, tag as comment):\n" + "\n".join(bad)


def test_dependabot_keeps_the_pinned_actions_current_monthly():
    text = (GH / "dependabot.yml").read_text(encoding="utf-8")
    assert re.search(r'package-ecosystem:\s*"?github-actions"?', text)
    assert re.search(r'directory:\s*"/"', text)
    assert re.search(r'interval:\s*"?monthly"?', text)
