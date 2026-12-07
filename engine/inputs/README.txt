Public-safe manual inputs read by engine/run_daily.py (tracked in git, so the GitHub job sees them).

red_flags.json     - written by the 07:45 india-745-morning-digest (format: engine/sources/manual_inputs.py).
                     Only public exchange-filing / news facts. Never holdings.
fundamentals.csv   - WP 1.7 (not built yet): one row per symbol with a source_url.

Neither file exists yet. Absent => pipeline_status shows the source as "disabled".
