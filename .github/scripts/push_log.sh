#!/usr/bin/env bash
# Append one run log to a log branch (audit 9 Dec 2026, OPS-09 and WEB-03).
#
#   bash .github/scripts/push_log.sh BRANCH LOG_FILE LATEST_NAME
#   e.g. push_log.sh daily-log /tmp/daily_log.txt daily_log.txt
#
# Before: each workflow force-pushed ONE orphan commit with a single un-retried `git push -f`; on 9 Dec 2026 GitHub
# rejected that push two seconds after the same job had pushed main (run 48229317599), the run went red although
# the list was published, and the branch only ever kept the last run.
# Now: the branch is fetched, the log is ADDED as logs/<IST date>_<run id>.txt (the newest LOG_KEEP files are kept,
# default 60), LATEST_NAME at the top is replaced with the same text (the place the log was always read from), and
# the commit is pushed without force. A rejected push or a failed fetch is tried again from a fresh copy, LOG_TRIES
# times (default 5) with a growing pause. Every commit also carries website/vercel.json =
# {"git":{"deploymentEnabled":false}} so Vercel never builds the branch (engine/ops/nodeploy.py).
# The calling step has `continue-on-error: true`: a log that cannot be pushed is a warning, never a red run.
#
# Environment: LOG_REMOTE (git URL; default https://x-access-token:$TOKEN@github.com/$GITHUB_REPOSITORY.git),
# GITHUB_RUN_ID, GITHUB_RUN_ATTEMPT, GITHUB_SHA; optional LOG_KEEP, LOG_TRIES, LOG_SLEEP_S (first pause, seconds),
# LOG_DIR (folder for the per-run files, default logs) and LOG_EXT (their extension, default txt) - e.g. the filings
# headline probe (Batch R.3) keeps filings_headline_probe/<IST date>_<run id>.json on probe-results.
# Writes only to branches named *-log or probe-results; never to main. Exit 0 = pushed, 1 = not pushed, 2 = refused.
set -u
BRANCH="${1:-}"; SRC="${2:-}"; LATEST="${3:-}"
KEEP="${LOG_KEEP:-60}"; TRIES="${LOG_TRIES:-5}"; PAUSE="${LOG_SLEEP_S:-10}"
DIR="${LOG_DIR:-logs}"; EXT="${LOG_EXT:-txt}"
case "$BRANCH" in
  *-log|probe-results) ;;
  *) echo "::error::push_log.sh writes only to *-log branches and probe-results (got '$BRANCH')"; exit 2 ;;
esac
case "$LATEST" in ""|*/*|.*) echo "::error::push_log.sh: bad latest file name '$LATEST'"; exit 2 ;; esac
[[ "$DIR" =~ ^[a-z0-9][a-z0-9_-]*$ ]] || { echo "::error::push_log.sh: bad LOG_DIR '$DIR'"; exit 2; }
[[ "$EXT" =~ ^[a-z0-9]+$ ]] || { echo "::error::push_log.sh: bad LOG_EXT '$EXT'"; exit 2; }
[ -s "$SRC" ] || { echo "::warning::push_log.sh: log file '$SRC' is missing or empty; nothing pushed"; exit 1; }
SRC="$(cd "$(dirname "$SRC")" && pwd)/$(basename "$SRC")"
if [ -z "${LOG_REMOTE:-}" ]; then
  [ -n "${TOKEN:-}" ] && [ -n "${GITHUB_REPOSITORY:-}" ] || { echo "::error::push_log.sh: set LOG_REMOTE or TOKEN + GITHUB_REPOSITORY"; exit 2; }
  LOG_REMOTE="https://x-access-token:${TOKEN}@github.com/${GITHUB_REPOSITORY}.git"
fi
STAMP="$(TZ=Asia/Kolkata date +%F)_${GITHUB_RUN_ID:-local}"
[ "${GITHUB_RUN_ATTEMPT:-1}" = 1 ] || STAMP="${STAMP}_a${GITHUB_RUN_ATTEMPT}"

one_try () {
  # $1 = empty work folder. 0 = pushed (or nothing new), anything else = try again.
  local w="$1" rc=0
  git ls-remote --exit-code --heads "$LOG_REMOTE" "$BRANCH" >/dev/null 2>&1 || rc=$?
  if [ "$rc" -eq 0 ]; then
    git clone -q --depth 1 --branch "$BRANCH" "$LOG_REMOTE" "$w/b" >/dev/null 2>&1 || return 1
  elif [ "$rc" -eq 2 ]; then                                   # the branch does not exist yet: first log
    git init -q "$w/b" && git -C "$w/b" remote add origin "$LOG_REMOTE" \
      && git -C "$w/b" symbolic-ref HEAD "refs/heads/$BRANCH" || return 1
  else
    return 1                                                   # remote not readable right now
  fi
  cd "$w/b" || return 1
  mkdir -p "$DIR" website || return 1
  cp "$SRC" "$DIR/$STAMP.$EXT" && cp "$SRC" "$LATEST" || return 1
  echo '{"git":{"deploymentEnabled":false}}' > website/vercel.json || return 1
  ls -1 "$DIR" | LC_ALL=C sort | head -n "-$KEEP" | while IFS= read -r f; do rm -f -- "$DIR/$f"; done
  git add -A || return 1
  if git diff --cached --quiet; then echo "push_log: $BRANCH already has this log"; return 0; fi
  git -c user.name="log-bot" -c user.email="log-bot@users.noreply.github.com" \
    commit -qm "$BRANCH run ${GITHUB_RUN_ID:-local} (${GITHUB_SHA:-no sha})" || return 1
  git push -q origin "HEAD:refs/heads/$BRANCH" >/dev/null 2>&1 || return 1
  echo "push_log: $BRANCH <- $DIR/$STAMP.$EXT and $LATEST ($(ls -1 "$DIR" | wc -l | tr -d ' ') log file(s) kept)"
}

i=0
while [ "$i" -lt "$TRIES" ]; do
  i=$((i+1))
  W="$(mktemp -d)"
  if ( one_try "$W" ); then exit 0; fi
  echo "push_log: try $i of $TRIES for $BRANCH failed"
  [ "$i" -ge "$TRIES" ] || sleep $((PAUSE * i))
done
echo "::warning::push_log.sh: $BRANCH not updated after $TRIES tries (the run itself is not affected)"
exit 1
