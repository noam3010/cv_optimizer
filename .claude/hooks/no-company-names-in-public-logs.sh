#!/usr/bin/env bash
# PreToolUse hook on Bash: refuse a `git commit` or `git push` that would publish a
# company name in `progress logs/`.
#
# Why this exists: this repo is PUBLIC. `.gitignore` already keeps `private/`,
# `applications/` and `work/` out of it, and that has held - the 44 published progress
# logs name no company, no email and no phone number. But `progress logs/` is tracked,
# and on 2026-12-21 a log reached a local commit naming an employer's plan file under
# `work/`. It was caught before `git push` by hand.
# The rule it broke was written in prose, in the autoMode environment block:
# "Company names the user applied to and CV text do not go into a public repo or a
# published progress log." Prose is a request. This is the gate.
#
# Why PreToolUse and not a git pre-commit hook: a git hook lives in `.git/hooks`, which
# is not committed and is lost on a fresh clone. This travels with the repo, and it
# also covers `git push`, which is the moment that actually makes something public.
#
# What it checks, and why it is deliberately narrow: the leak shape is a path -
# `work/<company>-<role>.json` or `applications/<company>-<role>`. Those are
# cross-referenced against the real folder names in `applications/`, so a generic path
# like `work/runs` or `shortlist-2026-12-08` never trips it. A second, looser check
# catches the name in plain prose, but only for tokens of 5+ characters that are not
# ordinary English, because an earlier draft of this check flagged "bank", "icon" and
# "media" in perfectly clean sentences. A blocking hook that cries wolf gets removed.
#
# Exit 2 blocks the command and shows the reason. Anything else lets it through.

set -uo pipefail

# Generic words that are also the start of a company folder name. Matching these in
# prose produces false alarms, so the prose check skips them.
STOPLIST="media bank data tech group grupa cloud smart people first global digital
systems works workday solutions services partners"

cmd=$(python3 -I -c 'import json,sys
try: print(json.load(sys.stdin).get("tool_input",{}).get("command",""))
except Exception: print("")' 2>/dev/null)

case "$cmd" in
  *"git commit"*|*"git push"*) ;;
  *) exit 0 ;;
esac

cd "${CLAUDE_PROJECT_DIR:-.}" 2>/dev/null || exit 0
[ -d applications ] || exit 0
[ -d .git ] || exit 0

case "$cmd" in
  *"git push"*) files=$(git diff --name-only "@{upstream}..HEAD" 2>/dev/null) ;;
  *)            files=$(git diff --cached --name-only 2>/dev/null) ;;
esac

logs=$(printf '%s\n' "$files" | grep '^progress logs/' || true)
[ -n "$logs" ] || exit 0

# Leading token of every real application folder: the company, in effect.
companies=$(ls applications 2>/dev/null | sed 's/[-_].*//' | tr 'A-Z' 'a-z' | sort -u)
[ -n "$companies" ] || exit 0

findings=""
while IFS= read -r f; do
  [ -f "$f" ] || continue
  lower=$(tr 'A-Z' 'a-z' < "$f")

  # 1. Path-shaped mentions: work/<slug> or applications/<slug>
  for slug in $(printf '%s' "$lower" | grep -oE '(work|applications)/[a-z0-9_-]+' | sed -E 's#^(work|applications)/##' | sed 's/[-_].*//' | sort -u); do
    if printf '%s\n' "$companies" | grep -qx -- "$slug"; then
      findings="$findings
  $f - a path naming the application folder '$slug'"
    fi
  done

  # 2. The name in plain prose, for distinctive tokens only.
  for c in $companies; do
    [ ${#c} -ge 5 ] || continue
    case " $STOPLIST " in *" $c "*) continue ;; esac
    if printf '%s' "$lower" | grep -qw -- "$c"; then
      findings="$findings
  $f - the word '$c' in the text"
    fi
  done
done <<< "$logs"

if [ -n "$findings" ]; then
  cat >&2 <<MSG
Blocked: this would publish a company name in a public repo.

github.com/noam3010/cv_optimizer is public, and 'progress logs/' is tracked. These
staged logs name an employer from applications/:
$findings

The repo's own rule is that company names applied to do not appear in a published
progress log. Reword the mention - "the plan file for a commerce-operations role",
"the employer" - the way the rest of these logs already do, then commit again.

If the name is meant to be public this time, say so and it can be allowed through.
MSG
  exit 2
fi

exit 0
