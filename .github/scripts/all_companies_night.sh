#!/usr/bin/env bash
# Batch 5 (D216, D217; G387): the night of the companies outside the Nifty 500. Called by job all-companies of market_data.yml (when
# engine/config/model.json companies.active is "all") and by the trial run (all_companies_trial.yml). Writes branch market-data-all only.
#   all_companies_night.sh FIRST_STORE LISTS_DIR     FIRST_STORE = a checkout of market-data with tonight's nse_equity_symbols.csv,
#                                                    LISTS_DIR = tonight's niftyindices lists (constituents.py fetch; may be empty)
# 1. the list of all companies made new; 2. prices of the day, 5 years for a company that is new on it; 3. checks; 4. one push.
# Nothing is pushed before the checks: a run that breaks off leaves the verified store of the day before, and the engine then gives no
# new Buy (STORE_INCOMPLETE) while the 500 keep their sell rules. One squashed commit, as market_data.yml does.
# TOKEN and GITHUB_REPOSITORY from the workflow, or STORE_REMOTE (tests). BUDGET_MINUTES: no new pass after them.
set -euo pipefail
BRANCH=market-data-all
FIRST="$1"; LISTS="$2"; DIR="${STORE_DIR:-store_all}"
RUN="${GITHUB_RUN_ID:-local}"; TRY="${GITHUB_RUN_ATTEMPT:-1}"
PY="${PYTHON:-python}"
URL="${STORE_REMOTE:-https://x-access-token:${TOKEN:-}@github.com/${GITHUB_REPOSITORY:-}.git}"
HERE="$(cd "$(dirname "$0")" && pwd)"; U="$HERE/../../engine/universe"
END=$(( $(date +%s) + ${BUDGET_MINUTES:-240} * 60 ))

# ---- the store; a branch that cannot be read stops the night, "no such branch" is no fault here: Batch 4 filled it
bash "$HERE/branch_state.sh" "$URL" "$BRANCH" > /dev/null || { echo "::error::$BRANCH cannot be read"; exit 1; }
git clone -q --depth 1 --branch "$BRANCH" "$URL" "$DIR"
git -C "$DIR" config user.name "market-data-bot"; git -C "$DIR" config user.email "market-data-bot@users.noreply.github.com"

# ---- 1. the list: every fault keeps the list of the day before
ASOF=$("$PY" -c "import json,sys; print(json.load(open(sys.argv[1]))['last_ok_at_ist'][:10])" "$FIRST/nse_equity_symbols.json")
"$PY" "$U/companies.py" first-quotes --symbols "$FIRST/nse_equity_symbols.csv" --asof "$ASOF" --out "$DIR/first_quotes.json" \
  || echo "::warning::NSE's first quotes were not read: a new symbol of an old company is not named tonight"
SME=(); if "$PY" "$U/companies.py" sme --out sme.json; then SME=(--sme sme.json); else echo "::warning::NSE's list of SME shares was not read; the list is made without that check"; fi
"$PY" "$U/all_companies.py" build --symbols "$FIRST/nse_equity_symbols.csv" --asof "$ASOF" --store "$FIRST" --store "$DIR" \
  --first-quotes "$DIR/first_quotes.json" --total-market "$LISTS/ind_niftytotalmarket_list.csv" "${SME[@]}" \
  --out "$DIR/all_companies.csv" --manifest "$DIR/all_companies_manifest.json" \
  || echo "::warning::the list of all companies was not made new; the one of the day before counts"
LIST="$DIR/all_companies.csv"; [ -f "$LIST" ] || LIST="$HERE/../../engine/config/universe/all_companies.csv"
"$PY" "$U/companies.py" outside --list "$LIST" --out outside.csv

# ---- 2. the prices
pass=0; idle=0; before=""; rc=0
while true; do
  pass=$((pass+1)); mins=$(( (END - $(date +%s)) / 60 )); rc=0
  [ "$mins" -gt 0 ] || { echo "time used up; the next run goes on"; break; }
  "$PY" "$U/backfill.py" run --store "$DIR" --universe outside.csv --max-symbols 400 --budget-minutes "$mins" --run-id "$RUN.$TRY" > run.log 2>&1 || rc=$?
  grep -E 'FAILED|NO BAR|SHORT ANSWER|^target|^::' run.log | cut -c1-250 | tail -40 || true
  left=$("$PY" -c "import json,sys; print(len(json.load(open(sys.argv[1])).get('pending') or []))" "$DIR/manifest.json")
  echo "pass $pass exit $rc pending $left $(date -u +%FT%TZ)"
  [ "$rc" -eq 0 ] || [ "$rc" -eq 10 ] || { tail -5 run.log; echo "::error::NSE not reachable or a fault (exit $rc); nothing is pushed"; exit 1; }
  [ "$rc" -eq 10 ] || break
  if [ "$left" = "$before" ]; then idle=$((idle+1)); else idle=0; fi; before=$left
  [ "$idle" -lt 2 ] || { echo "no progress in 2 passes ($left pending)"; break; }
done

# ---- 3. the checks, one row per company
vrc=0; "$PY" "$U/backfill.py" verify --store "$DIR" --universe outside.csv --checks "${CHECKS:-30}" --run-id "$RUN.$TRY" > "$DIR/verify.txt" 2>&1 || vrc=$?
grep -h '^VERIFY_WARNING' "$DIR/verify.txt" | cut -c1-300 | head -20 | sed 's/^/::warning::/' || true
"$PY" "$U/companies.py" coverage --list "$LIST" --store "$DIR" | tee -a "$DIR/verify.txt"
tag="VERIFIED-OK"; [ "$vrc" -eq 0 ] || tag="VERIFY-FAILED exit $vrc"
echo "run $RUN: $tag" | tee -a "$DIR/verify.txt"

# ---- 4. the push; the words are those of market-data, so the same checks read them (engine/ops/store_verify.py)
cd "$DIR"
mkdir -p website && echo '{"git":{"deploymentEnabled":false}}' > website/vercel.json      # Vercel never builds a data branch (engine/ops/nodeploy.py)
git add -A
c=$(git commit-tree "$(git write-tree)" -m "market data $tag run $RUN")
git update-ref "refs/heads/$BRANCH" "$c"; git symbolic-ref HEAD "refs/heads/$BRANCH"; git reset -q
ok=0; for i in 1 2 3 4 5; do git push -qf origin "refs/heads/$BRANCH" && { ok=1; break; }; sleep $((i * ${STORE_SLEEP_S:-15})); done
[ "$ok" = 1 ] || { echo "::error::$BRANCH not pushed after 5 tries"; exit 1; }
echo "$BRANCH: $tag"
[ "$vrc" -eq 0 ]
