#!/usr/bin/env bash
# Commit the given paths and push, rebasing on top of anything pushed meanwhile (the clock runs several
# workflows close together). Append-only logs merge with the union driver (.gitattributes).
# usage: bash tools/commit_push.sh "commit message" path-or-glob...
set -u
msg=$1; shift
git config user.name "github-actions[bot]"
git config user.email "41898283+github-actions[bot]@users.noreply.github.com"
for p in "$@"; do git add -- "$p" 2>/dev/null || true; done
if git diff --cached --quiet; then echo "nothing to commit"; exit 0; fi
git commit -q -m "$msg"
branch=$(git rev-parse --abbrev-ref HEAD)
for i in 1 2 3 4 5 6; do
  if git pull -q --rebase --autostash origin "$branch" && git push -q origin "HEAD:$branch"; then
    echo "pushed: $msg"; exit 0
  fi
  git rebase --abort 2>/dev/null || true
  echo "push attempt $i failed; retrying"
  sleep $((i * 5))
done
echo "::error::could not push after 6 attempts: $msg"
exit 1
