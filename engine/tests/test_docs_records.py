"""Old records (29 Dec 2026; D49, D234; gaps G104, G107 to G109, G111, G115, G136, G137): one set of documents and requirement rows with a true
status. The two old files are short: they hold what nothing else holds, and say where each old section went, because comments still cite the numbers."""
import csv
import hashlib
import re
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
PM, SPEC, README = (Path(REPO, f).read_text(encoding="utf-8") for f in ("PROJECT_MASTER.md", "RESEARCH_UPGRADE_SPEC.md", "README.md"))
with open(REPO / "requirements" / "COMPLETE_REQUIREMENTS_REGISTER.csv", encoding="utf-8-sig", newline="") as fh:
    ROWS = list(csv.DictReader(fh))
BY_ID = {r["ID"]: r for r in ROWS}
STATUS = {"Done", "Done (standing rule)", "Keep", "Superseded", "Cut"}
RULE_ID = r"(?:AD\d+|D\d+[a-z]?|PR?\d+|PROJECT_MASTER\.md 11)"


def tracked():
    r = subprocess.run(["git", "ls-files"], cwd=REPO, capture_output=True, text=True, timeout=30)
    if r.returncode != 0:
        pytest.skip("not a git checkout")
    return [f for f in r.stdout.splitlines() if (REPO / f).is_file()]


# ---------------------------------------------------------------- the two old files
def test_the_old_files_stay_short():
    assert len(PM) < 25_000 and len(SPEC) < 75_000
    for text, name in ((PM, "PROJECT_MASTER.md"), (SPEC, "RESEARCH_UPGRADE_SPEC.md")):
        assert re.search(rf"git show [0-9a-f]{{7,40}}:{re.escape(name)}", text), "how to get the last full text"


def test_no_code_or_workflow_reads_the_old_files():
    """A comment or a `source` text may name them; nothing may open them."""
    me = "engine/tests/" + Path(__file__).name
    opens = re.compile(r"""(?:open\(|read_text|REPO */|ROOT */|cat |sed |grep )[^\n]{0,60}["' /](?:PROJECT_MASTER|RESEARCH_UPGRADE_SPEC)\.md""")
    for f in tracked():
        if f != me and re.search(r"\.(?:py|yml|sh|mjs|js|gs)$", f):
            assert not opens.search((REPO / f).read_text(encoding="utf-8")), f


def test_every_cited_section_of_project_master_has_a_home():
    table = PM.split("## Where each old section is now")[1].split("\n## 6. ")[0]
    homes = set()
    for cell in re.findall(r"^\| (\d[^|]*)\|", table, re.M):
        for a, b in re.findall(r"(\d+(?:\.\d+)?)(?: to (\d+\.\d+))?", cell):
            homes.add(a)
            if b:
                top, lo, hi = a.split(".")[0], int(a.split(".")[1]), int(b.split(".")[1])
                homes |= {f"{top}.{n}" for n in range(lo, hi + 1)}
    cited = set()
    for f in tracked():
        if re.search(r"\.(?:py|yml|js|mjs|gs|css|html)$", f) or f.startswith("engine/config/"):
            text = (REPO / f).read_text(encoding="utf-8", errors="ignore")
            cited |= set(re.findall(r"PROJECT_MASTER(?:\.md)?,? (?:section )?(\d+(?:\.\d+)*)", text))
    assert cited, "no citation found: the search is broken"
    for c in cited:
        assert any(c == h or c.startswith(h + ".") or h.startswith(c + ".") for h in homes), c


def test_every_cited_section_of_the_spec_is_there_or_named():
    heads = set(re.findall(r"^#{2,3} (\d+(?:\.\d+)?)", SPEC, re.M)) | {"11", "12"}
    gone = SPEC.split("| Taken out |")[1].split("\n\n")[0]
    for f in tracked():
        if re.search(r"\.(?:py|yml)$", f):
            text = (REPO / f).read_text(encoding="utf-8")
            for c in re.findall(r"RESEARCH_UPGRADE_SPEC(?:\.md)?,? (?:section )?(\d+(?:\.\d+)?)", text):
                assert c in heads or c.split(".")[0] in heads or re.search(rf"\b{re.escape(c)}\b", gone), (f, c)


def test_the_wrong_texts_of_g107_are_gone():
    for text in (PM, SPEC, README):
        for bad in ("first real run 9 Dec", "First real run 9 Dec", "caf51a4", "parts under 10 MB", "still in git history", "NSE blocks GitHub"):
            assert bad not in text, bad


def test_the_runbook_is_in_the_readme_only():
    assert README.count("\n### 5.2 ") == 1 and README.count("\n### 5.1 ") == 1 and README.count("\n### 5. ") == 1
    assert "\n### 5.2 " not in PM and "README.md#operations-runbook" in PM


# ---------------------------------------------------------------- the 140 requirements
def test_jays_words_are_unchanged():
    """The first six columns are Jay's own words and their source: never changed (PROJECT_MASTER.md 11)."""
    assert len(ROWS) == 140
    blob = "\x1e".join("\x1f".join(r[c] for c in ("ID", "Category", "Requirement", "Full_wording", "Source", "Status")) for r in ROWS)
    assert hashlib.sha256(blob.encode("utf-8")).hexdigest() == "52bc390d9dbdb521666b0cc7f6c350ee0501fac92edd488e1aecc890dca90c2b"


def test_every_row_has_a_known_status_and_a_date():
    for r in ROWS:
        assert r["Triage_B4"] in STATUS, (r["ID"], r["Triage_B4"])
        assert re.fullmatch(r"2026-\d\d-\d\d|20[2-9]\d-\d\d-\d\d", r["Triage_date"]), r["ID"]
        assert len(r["Triage_reason_evidence"]) > 10, r["ID"]


def test_an_open_row_names_the_gap_that_is_missing():
    for r in ROWS:
        if r["Triage_B4"] == "Keep":
            assert re.match(r"G\d{3}: ", r["Triage_reason_evidence"]), r["ID"]


def test_a_standing_rule_names_its_home():
    rules = [r for r in ROWS if r["Triage_B4"] == "Done (standing rule)"]
    assert len(rules) >= 25
    for r in rules:
        assert re.match(rf"{RULE_ID}(?:, {RULE_ID})*: ", r["Triage_reason_evidence"]), r["ID"]


def test_a_cut_row_names_jays_own_yes():
    for r in ROWS:
        if r["Triage_B4"] == "Cut":
            assert "Jay's own yes" in r["Triage_reason_evidence"] and re.search(r"\bA?D\d+", r["Triage_reason_evidence"]), r["ID"]


def test_the_thirteen_rows_of_the_chatgpt_time_are_superseded():
    ids = {f"V{n:03d}" for n in (*range(12, 20), *range(79, 84))}
    assert {r["ID"] for r in ROWS if r["Triage_B4"] == "Superseded"} == ids
    for i in ids:
        assert re.match(r"\(D10\) by \w+", BY_ID[i]["Triage_reason_evidence"]), i


def test_no_row_says_that_nse_blocks_or_names_a_deleted_program():
    names = {f.rsplit("/", 1)[-1] for f in tracked()} | {"holdings.csv"}
    for r in ROWS:
        t = r["Triage_reason_evidence"]
        assert not re.search(r"(?i)NSE blocks|still to come|newspapers MISSING after", t), r["ID"]
        for f in re.findall(r"[\w./]+\.(?:py|yml|mjs|gs)\b", t):
            assert f.rsplit("/", 1)[-1] in names, (r["ID"], f)
