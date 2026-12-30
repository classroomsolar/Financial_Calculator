#!/usr/bin/env bash
# Put finished files on main as one commit (audit 1, P3-2). Used by daily_run.yml, step "Commit latest.json only".
#
#   bash .github/scripts/publish_main.sh MODE SUBJECT BODY FILE...
#
# Before: `git pull --rebase` on the run's own commit. latest.json is one line, so a list that came out while this run was working
# gave a conflict, all tries failed and this run's list never came out.
# Now: every try starts from the newest main in a folder of its own and puts this run's files on top. A FILE that is not there is
# taken off main too (an old price history never stays beside a new list, AR-W18). When the list on main is another one than the one
# schedule_guard.py publish-check has seen (/tmp/live_latest.json), it is asked again before anything is written (G029, D62).
# Environment: PUBLISH_TRIES (5), PUBLISH_SLEEP_S (10), LIVE_COPY (/tmp/live_latest.json).
# Exit 0 = pushed, nothing new or the guard keeps the live list; 1 = not pushed.
set -u
MODE="$1"; SUBJECT="$2"; BODY="$3"; shift 3
TRIES="${PUBLISH_TRIES:-5}"; PAUSE="${PUBLISH_SLEEP_S:-10}"; LIVE_COPY="${LIVE_COPY:-/tmp/live_latest.json}"
LIST=website/data/latest.json
TOP="$(git rev-parse --show-toplevel)" || exit 1
cd "$TOP" || exit 1
WORK="$(mktemp -d)"; trap 'git worktree remove --force "$WORK/w" >/dev/null 2>&1; rm -rf "$WORK"' EXIT

one_try () {   # 0 = done, 1 = try again
  git worktree remove --force "$WORK/w" >/dev/null 2>&1; rm -rf "$WORK/w"; git worktree prune
  git fetch -q origin main && git worktree add -q --detach "$WORK/w" FETCH_HEAD || return 1
  if [ -f "$WORK/w/$LIST" ] && ! cmp -s "$WORK/w/$LIST" "$LIVE_COPY"; then
    cp "$WORK/w/$LIST" "$LIVE_COPY"
    local pc; pc="$(python engine/ops/schedule_guard.py publish-check --mode "$MODE" --live-latest "$LIVE_COPY" --new-latest "$LIST" 2>&1)" || pc="publish=false
reason=publish-check failed (fail closed): $pc"
    if ! printf '%s\n' "$pc" | grep -qx "publish=true"; then
      echo "::notice::latest.json kept: $(printf '%s\n' "$pc" | sed -n 's/^reason=//p' | head -1)"; return 0
    fi
  fi
  local f
  for f in "$@"; do
    if [ -f "$f" ]; then mkdir -p "$WORK/w/$(dirname "$f")" && cp "$f" "$WORK/w/$f" && git -C "$WORK/w" add -- "$f" || return 1
    else git -C "$WORK/w" rm -q --ignore-unmatch -- "$f" || return 1; fi
  done
  if git -C "$WORK/w" diff --cached --quiet; then echo "latest.json unchanged"; return 0; fi
  git -C "$WORK/w" commit -q -m "$SUBJECT" -m "$BODY" || return 1
  git push -q origin "$(git -C "$WORK/w" rev-parse HEAD):refs/heads/main" || return 1      # from the checkout: its login is stored there
  echo "published: $(git -C "$WORK/w" log -1 --format='%h %s')"
}

for i in $(seq "$TRIES"); do
  one_try "$@" && exit 0
  echo "publish try $i of $TRIES failed"; sleep "$PAUSE"
done
echo "::error::the new list could not be put on main"; exit 1
