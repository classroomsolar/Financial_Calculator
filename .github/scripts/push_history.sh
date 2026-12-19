#!/usr/bin/env bash
# MG-1 (G081 part 2): add this run's trimmed latest.json to the orphan branch history-log.
#
#   bash .github/scripts/push_history.sh LATEST_JSON MODE
#   e.g. push_history.sh website/data/latest.json morning   (MODE = morning, evening or weekly; G282)
#
# The file work is engine/ops/history_log.py (trim: no price_history, no news, no watchlist[].components; the
# validator's privacy walk; history/<IST date>_<mode>.json.gz, deterministic gzip; newest 260 kept; the no-deploy
# markers website/vercel.json and vercel.json). This script only does the git part, in the pattern of push_log.sh:
# fetch the branch (depth 1), add, commit, push without force; a rejected push or a failed fetch is tried again from
# a fresh copy, HISTORY_TRIES times (default 5) with a growing pause.
# Monthly reset (Gaps_list 18.1 G081): when reset_month.txt on the branch is not this IST month (or the branch is
# new), the commit is ONE new orphan commit carrying the current tree - the newest 260 files - pushed with
# --force-with-lease on the head that was fetched (a push that raced another writer is refused and tried again).
# Only the old git history goes; a kept file never does.
# The calling step has `continue-on-error: true`: a history copy that cannot be pushed is a warning, never a red run.
#
# Environment: HISTORY_REMOTE (git URL; default https://x-access-token:$TOKEN@github.com/$GITHUB_REPOSITORY.git),
# GITHUB_RUN_ID, GITHUB_SHA; optional HISTORY_KEEP (260), HISTORY_TRIES, HISTORY_SLEEP_S (first pause, seconds),
# HISTORY_DATE (YYYY-MM-DD) and HISTORY_MONTH (YYYY-MM) - both default to today in IST; tests set them.
# Writes only to branch history-log. Exit 0 = pushed (or nothing new), 1 = not pushed, 2 = refused.
set -u
BRANCH=history-log
SRC="${1:-}"; MODE="${2:-}"
KEEP="${HISTORY_KEEP:-260}"; TRIES="${HISTORY_TRIES:-5}"; PAUSE="${HISTORY_SLEEP_S:-10}"
DAY="${HISTORY_DATE:-$(TZ=Asia/Kolkata date +%F)}"
MONTH="${HISTORY_MONTH:-$(TZ=Asia/Kolkata date +%Y-%m)}"
HERE="$(cd "$(dirname "$0")/../.." && pwd)"
PY="${PYTHON:-python}"
case "$MODE" in morning|evening|weekly) ;; *) echo "::warning::push_history.sh: mode '$MODE' is not kept (morning, evening, weekly only)"; exit 2 ;; esac
[[ "$DAY" =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}$ ]] || { echo "::error::push_history.sh: bad date '$DAY'"; exit 2; }
[[ "$MONTH" =~ ^[0-9]{4}-[0-9]{2}$ ]] || { echo "::error::push_history.sh: bad month '$MONTH'"; exit 2; }
[[ "$KEEP" =~ ^[1-9][0-9]*$ ]] || { echo "::error::push_history.sh: bad HISTORY_KEEP '$KEEP'"; exit 2; }
[ -s "$SRC" ] || { echo "::warning::push_history.sh: '$SRC' is missing or empty; nothing pushed"; exit 1; }
SRC="$(cd "$(dirname "$SRC")" && pwd)/$(basename "$SRC")"
if [ -z "${HISTORY_REMOTE:-}" ]; then
  [ -n "${TOKEN:-}" ] && [ -n "${GITHUB_REPOSITORY:-}" ] || { echo "::error::push_history.sh: set HISTORY_REMOTE or TOKEN + GITHUB_REPOSITORY"; exit 2; }
  HISTORY_REMOTE="https://x-access-token:${TOKEN}@github.com/${GITHUB_REPOSITORY}.git"
fi

one_try () {
  # $1 = empty work folder. 0 = pushed (or nothing new), 3 = refused by history_log.py, anything else = try again.
  local w="$1" rc=0 old="" msg
  git ls-remote --exit-code --heads "$HISTORY_REMOTE" "$BRANCH" >/dev/null 2>&1 || rc=$?
  if [ "$rc" -eq 0 ]; then
    git clone -q --depth 1 --branch "$BRANCH" "$HISTORY_REMOTE" "$w/b" >/dev/null 2>&1 || return 1
    old="$(git -C "$w/b" rev-parse HEAD)" || return 1
  elif [ "$rc" -eq 2 ]; then                                   # the branch does not exist yet: first copy
    git init -q "$w/b" && git -C "$w/b" remote add origin "$HISTORY_REMOTE" \
      && git -C "$w/b" symbolic-ref HEAD "refs/heads/$BRANCH" || return 1
  else
    return 1                                                   # remote not readable right now
  fi
  "$PY" "$HERE/engine/ops/history_log.py" add --latest "$SRC" --branch-dir "$w/b" --mode "$MODE" --date "$DAY" \
    --keep "$KEEP" || { rc=$?; [ "$rc" -eq 3 ] && return 3; return 1; }
  cd "$w/b" || return 1
  msg="history-log $DAY $MODE run ${GITHUB_RUN_ID:-local} (${GITHUB_SHA:-no sha})"
  if [ -n "$old" ] && [ "$(cat reset_month.txt 2>/dev/null)" = "$MONTH" ]; then
    git add -A || return 1
    if git diff --cached --quiet; then echo "push_history: $BRANCH already has this copy"; return 0; fi
    git -c user.name="history-bot" -c user.email="history-bot@users.noreply.github.com" commit -qm "$msg" || return 1
    git push -q origin "HEAD:refs/heads/$BRANCH" >/dev/null 2>&1 || return 1
  else
    # monthly reset (or the first copy): one orphan commit with the current tree, nothing else
    echo "$MONTH" > reset_month.txt && git add -A || return 1
    local tree c
    tree="$(git write-tree)" || return 1
    c="$(git -c user.name="history-bot" -c user.email="history-bot@users.noreply.github.com" \
         commit-tree "$tree" -m "$msg; monthly reset $MONTH (old history dropped, newest $KEEP files kept)")" || return 1
    if [ -n "$old" ]; then
      git push -q --force-with-lease="refs/heads/$BRANCH:$old" origin "$c:refs/heads/$BRANCH" >/dev/null 2>&1 || return 1
    else
      git push -q origin "$c:refs/heads/$BRANCH" >/dev/null 2>&1 || return 1
    fi
    echo "push_history: monthly reset $MONTH (one orphan commit)"
  fi
  echo "push_history: $BRANCH <- history/${DAY}_${MODE}.json.gz ($(ls -1 history | wc -l | tr -d ' ') file(s) kept)"
}

i=0
while [ "$i" -lt "$TRIES" ]; do
  i=$((i+1))
  W="$(mktemp -d)"
  ( one_try "$W" ); rc=$?
  rm -rf "$W"
  [ "$rc" -eq 0 ] && exit 0
  if [ "$rc" -eq 3 ]; then echo "::warning::push_history.sh: copy refused by history_log.py; nothing pushed"; exit 2; fi
  echo "push_history: try $i of $TRIES for $BRANCH failed"
  [ "$i" -ge "$TRIES" ] || sleep $((PAUSE * i))
done
echo "::warning::push_history.sh: $BRANCH not updated after $TRIES tries (the run and the list are not affected)"
exit 1
