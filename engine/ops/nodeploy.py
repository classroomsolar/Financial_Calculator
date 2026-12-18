"""The "do not deploy this branch" marker for Vercel (audit 9 Dec 2026, WEB-03).

Vercel builds a commit only as its own files say. The rule "only `main` deploys" lives in `website/vercel.json`
(`git.deploymentEnabled`, PROJECT_MASTER section 12.3), a file the orphan data and log branches did not have - so
every push to one of them started a deployment that failed at once ("The specified Root Directory "website" does
not exist"; 170 of 257 deployments). Every writer of such a branch therefore also writes

    website/vercel.json = {"git":{"deploymentEnabled":false}}

on that branch: the Python publishers call write() below; the workflow push steps write the same bytes with the
shell line SHELL_LINE (engine/tests/test_audit_b3_workflows.py pins both). The file holds no data and is the only
file under website/ on those branches. Not provable offline: the next real pushes show whether Vercel stops
creating the deployments.

Branches that never deploy (kept in step with the workflows and the two publishers):
"""
from __future__ import annotations

from pathlib import Path

VERCEL_PATH = "website/vercel.json"
VERCEL_TEXT = '{"git":{"deploymentEnabled":false}}\n'
# the shell form used in .github/workflows/*.yml (run in the root of the branch checkout, or with a "$dir/" prefix)
SHELL_ECHO = """echo '{"git":{"deploymentEnabled":false}}' >"""
NO_DEPLOY_BRANCHES = (
    "market-data", "market-data-prev", "market-data-log", "news-facts", "filings-facts", "news-feeds",
    "paper-ledger", "redflag-archive", "daily-log", "ci-log", "probe-results", "redflag-probe-log",
    "fundamentals-probe-log", "backtest-log", "web-facts", "history-log",
)
__doc__ += "  " + ", ".join(NO_DEPLOY_BRANCHES) + ".\n"


def write(root) -> Path:
    """Write the marker under `root` (the top folder of a data/log branch checkout). Idempotent: unchanged bytes
    are not rewritten, so a branch that already has it gets no new diff. -> the file's path."""
    p = Path(root) / VERCEL_PATH
    if not (p.is_file() and p.read_text(encoding="utf-8") == VERCEL_TEXT):
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(VERCEL_TEXT, encoding="utf-8")
    return p
