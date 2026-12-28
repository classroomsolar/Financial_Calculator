"""Is a facts branch on the remote? For the publishers of news-facts and filings-facts (AI Studio audit #4 D15).

A fetch that fails for want of a network is not "the branch does not exist": the publisher then started an empty branch, and
every try to push it was refused. The same rule as .github/scripts/branch_state.sh (audit #3 C1): only an answer of the
remote that it has no such branch counts as missing."""
from __future__ import annotations

import subprocess
import time

TRIES, PAUSE_S = 5, 5


def fetch(repo, remote: str, branch: str, *, runner=subprocess.run, sleep=time.sleep, tries: int = TRIES) -> str:
    """Fetches the branch into FETCH_HEAD -> "ok" | "missing" (the remote answered: no such branch) | "error"."""
    def git(*args):
        return runner(["git", *args], cwd=str(repo), capture_output=True, text=True)
    for i in range(1, tries + 1):
        if git("fetch", "-q", remote, branch).returncode == 0:
            return "ok"
        if git("ls-remote", "--exit-code", "--heads", remote, f"refs/heads/{branch}").returncode == 2:
            return "missing"
        if i < tries:
            sleep(PAUSE_S * i)
    return "error"
