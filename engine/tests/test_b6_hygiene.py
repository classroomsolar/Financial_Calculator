"""Batch 6 hygiene (BT-09 note, 10 Dec 2026): a dry run refuses the repo's real data folders even when the repo
copy itself sits inside the system temporary folder (a fresh clone under /tmp made the CODE-09 guard accept
`.data/filings-facts`)."""
import argparse
import sys
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))
import run_daily  # noqa: E402


def args(**kw):
    base = {attr: None for _, attr in run_daily.DRY_RUN_FOLDER_FLAGS}
    base.update(kw)
    return argparse.Namespace(**base)


def test_repo_data_folder_refused_even_when_repo_is_inside_tmp(monkeypatch):
    monkeypatch.setattr(run_daily.tempfile, "gettempdir", lambda: str(run_daily.REPO.parent))
    bad = run_daily.dry_run_refusals(args(filings_facts=str(run_daily.REPO / ".data" / "filings-facts")))
    assert bad and "real data folder" in bad[0]


def test_a_temporary_folder_outside_the_repo_is_still_accepted(tmp_path):
    assert run_daily.dry_run_refusals(args(news_facts=str(tmp_path / "nf"))) == []
