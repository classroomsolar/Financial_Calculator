"""Put a change on top of the newest state of a data branch, without force (audit 1, P1-12; last audit 1, LA09-3). Two jobs may write the same
branch at the same time: every try starts from a fresh copy, so nothing of the other one is lost. Stdlib only."""
from __future__ import annotations

import os
import re
import subprocess
import tempfile
import time
from pathlib import Path

from ops import nodeploy


def push_on_top(remote: str, branch: str, change, *, message: str, bot: str, tries: int = 5, pause_s: float = 10) -> str:
    """change(folder) writes into a fresh copy of the branch. -> what was done; raises RuntimeError after the last try."""
    def git(cwd, *a):
        return subprocess.run(["git", *a], cwd=cwd, capture_output=True, text=True, check=True).stdout
    last = None
    for k in range(tries):
        if k:
            time.sleep(pause_s)
        with tempfile.TemporaryDirectory() as t:
            try:
                git(t, "clone", "-q", "--depth", "1", "--branch", branch, remote, "b")
                b = Path(t) / "b"
                change(b)
                nodeploy.write(b)
                git(b, "add", "-A")
                if not git(b, "status", "--porcelain"):
                    return "nothing new"
                git(b, "-c", f"user.name={bot}", "-c", f"user.email={bot}@users.noreply.github.com", "commit", "-q", "-m", message)
                git(b, "push", "-q", "origin", f"HEAD:refs/heads/{branch}")
                return "pushed: " + ", ".join(git(b, "show", "--name-only", "--format=", "HEAD").split())
            except subprocess.CalledProcessError as e:
                last = (e.stderr or "").strip().splitlines()[-1:] or [str(e.returncode)]
    raise RuntimeError(f"branch {branch} not pushed after {tries} tries: {re.sub(r'//[^@/]*@', '//', last[0])[:200]}")


def copy_of(remote: str, branch: str, folder) -> Path | None:
    """The newest state of a branch in folder/b, only to read it. None when it cannot be had."""
    b = Path(folder) / "b"
    r = subprocess.run(["git", "clone", "-q", "--depth", "1", "--branch", branch, remote, str(b)], capture_output=True, text=True)
    return b if r.returncode == 0 else None


def remote_of(env: str) -> str:
    """The address to push to: the variable `env` (tests), else TOKEN and GITHUB_REPOSITORY of the workflow."""
    if os.environ.get(env):
        return os.environ[env]
    if os.environ.get("TOKEN") and os.environ.get("GITHUB_REPOSITORY"):
        return f"https://x-access-token:{os.environ['TOKEN']}@github.com/{os.environ['GITHUB_REPOSITORY']}.git"
    raise SystemExit(f"set {env}, or TOKEN and GITHUB_REPOSITORY")
