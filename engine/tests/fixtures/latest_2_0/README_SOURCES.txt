FIXTURE_latest_2_0_from_a440352.json
  A TEST FIXTURE, not today's data. It is the website/data/latest.json (schema 2.0) that the daily job
  committed to main at a440352 (7 Dec 2026, data_asof 2026-12-04), copied byte for byte with
  `git show a440352:website/data/latest.json`. Tests use it to prove the validator still accepts a valid
  2.0 document and that `--require 2.1` rejects it. Never quote its numbers as current market data.
  Tests must not read the live website/data/latest.json for this: the daily job replaces that file.
