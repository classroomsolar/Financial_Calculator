#!/usr/bin/env bash
# Batch 4 (G386): the data branch market-data-all, and no other. TOKEN and GITHUB_REPOSITORY from the workflow, or STORE_REMOTE.
#   all_prices_store.sh open DIR        check the branch out (empty when it does not exist yet)
#   all_prices_store.sh push DIR MSG    one squashed commit, force-pushed (keeps the branch small, as market_data.yml does)
set -euo pipefail
BRANCH=market-data-all
CMD="$1"; DIR="$2"
URL="${STORE_REMOTE:-https://x-access-token:${TOKEN:-}@github.com/${GITHUB_REPOSITORY:-}.git}"
HERE="$(cd "$(dirname "$0")" && pwd)"
case "$CMD" in
  open)
    st=0; bash "$HERE/branch_state.sh" "$URL" "$BRANCH" || st=$?
    [ "$st" = 0 ] || [ "$st" = 2 ] || exit 1
    if [ "$st" = 0 ]; then git clone -q --depth 1 --branch "$BRANCH" "$URL" "$DIR"
    else git init -q "$DIR"; git -C "$DIR" remote add origin "$URL"; git -C "$DIR" symbolic-ref HEAD "refs/heads/$BRANCH"; fi
    git -C "$DIR" config user.name "all-prices-bot"
    git -C "$DIR" config user.email "all-prices-bot@users.noreply.github.com" ;;
  push)
    cd "$DIR"
    # Vercel must never build a data branch (engine/ops/nodeploy.py)
    mkdir -p website && echo '{"git":{"deploymentEnabled":false}}' > website/vercel.json
    git add -A
    c=$(git commit-tree "$(git write-tree)" -m "$3")
    git update-ref "refs/heads/$BRANCH" "$c"; git symbolic-ref HEAD "refs/heads/$BRANCH"; git reset -q
    for i in 1 2 3 4 5; do git push -qf origin "refs/heads/$BRANCH" && exit 0; sleep $((i * ${STORE_SLEEP_S:-15})); done
    echo "::error::$BRANCH not pushed after 5 tries"; exit 1 ;;
  *) echo "open or push"; exit 1 ;;
esac
