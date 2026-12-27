#!/usr/bin/env bash
# Does a branch exist on the remote? (AI Studio audit #3 C1, C2, C6.)
#
#   bash .github/scripts/branch_state.sh REMOTE BRANCH
#
# Exit 0 = it exists (its head sha is printed), 2 = the remote answered and has no such branch, 1 = no answer after
# BRANCH_TRIES tries (default 5; pause BRANCH_SLEEP_S seconds, growing, default 5).
#
# Why: `if git ls-remote --exit-code ...; then clone; else git init; fi` took every error (a timeout, HTTP 5xx: exit 128) for
# "no such branch". The market-data job would then have started an empty store and force-pushed it over the real one, and
# the morning run would have used yesterday's prices or no news, in green. A caller starts a new branch only on exit 2 and
# stops on exit 1. The remote (it holds the token) is never printed.
set -u
REMOTE="${1:-}"; BRANCH="${2:-}"
TRIES="${BRANCH_TRIES:-5}"; PAUSE="${BRANCH_SLEEP_S:-5}"
[ -n "$REMOTE" ] && [ -n "$BRANCH" ] || { echo "::error::branch_state.sh: REMOTE and BRANCH are needed" >&2; exit 1; }
i=0
while [ "$i" -lt "$TRIES" ]; do
  i=$((i+1)); rc=0
  out="$(git ls-remote --exit-code --heads "$REMOTE" "refs/heads/$BRANCH" 2>/dev/null)" || rc=$?
  if [ "$rc" -eq 0 ] && [ -n "$out" ]; then echo "${out%%[[:space:]]*}"; exit 0; fi
  [ "$rc" -eq 2 ] && exit 2
  echo "branch_state: try $i of $TRIES for $BRANCH: git ls-remote exit $rc" >&2
  [ "$i" -ge "$TRIES" ] || sleep $((PAUSE * i))
done
echo "::error::branch $BRANCH could not be read after $TRIES tries: this is not taken for 'no such branch', the step stops" >&2
exit 1
