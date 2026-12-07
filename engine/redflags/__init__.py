"""Red flags (Step 2D): official red-flag sources, company mapping, SUSPECTED/CONFIRMED rules.

  sources.py      readers (RSS/Atom and the IBBI HTML list) -> normalised official items
  company_map.py  item text -> NSE symbol via the Nifty 500 universe file (conservative)
  rules.py        keyword rules with negation, hard events, levels (D20)
  output.py       red_flags.json that build_latest.load_red_flags reads unchanged
  probe.py        source-health probe run by .github/workflows/redflag_probe.yml
  run.py          command line: read the enabled sources and write a candidate red_flags.json

Research labels only. Nothing here places orders.
"""
