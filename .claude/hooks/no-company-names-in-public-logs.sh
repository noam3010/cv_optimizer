#!/usr/bin/env bash
# PreToolUse hook on Bash: refuse a `git commit` or `git push` that would publish a
# company name in `progress logs/` or in a commit message.
#
# Why this exists: this repo is PUBLIC. `.gitignore` already keeps `private/`,
# `applications/` and `work/` out of it. But `progress logs/` is tracked, and on
# 2026-12-21 a log reached a local commit naming an employer's plan file under `work/`.
# It was caught before `git push` by hand. Prose is a request. This is the gate.
#
# Why PreToolUse and not a git pre-commit hook: a git hook lives in `.git/hooks`, which
# is not committed and is lost on a fresh clone. This travels with the repo, and it
# also covers `git push`, which is the moment that actually makes something public.
#
# What it reads:
#   commit - every new or changed log, staged or not, plus the command itself. The hook
#            runs before the command does, so with `git add -A && git commit` nothing is
#            staged yet, and looking only at the index saw nothing. The command holds
#            the commit message.
#   push   - the messages and added log lines of every commit no remote has yet. Not the
#            files on disk: a name cleaned up in a later commit is still published by
#            the earlier one.
#   A command that does both gets both.
#
# What counts as a name: a path into `work/` or `applications/` that starts with a real
# employer; a distinctive employer name of 5+ letters in any case; or a shorter one
# spelled exactly as the employer spells it. An earlier draft flagged "bank", "icon" and
# "media" in clean sentences, and a blocking hook that cries wolf gets removed.
#
# It is a backstop. A name in another file, or a message built in a variable or typed in
# an editor, is only caught at push or not at all.
#
# Exit 2 blocks the command and shows the reason. Anything else lets it through.

set -uo pipefail

# Generic words that are also the start of a company name.
STOPLIST="media bank data tech group grupa cloud smart people first global digital
systems works workday solutions services partners the"

cmd=$(python3 -I -c 'import json,sys
try: print(json.load(sys.stdin).get("tool_input",{}).get("command",""))
except Exception: print("")' 2>/dev/null)

# `git commit`, and also `git -C some/path commit` or `git --no-pager push`.
GIT="(^|[^[:alnum:]_])git([[:space:]]+-[^[:space:]]+([[:space:]]+(\"[^\"]*\"|'[^']*'|[^-[:space:]][^[:space:]]*))?)*[[:space:]]+"
is() { grep -qE "$GIT$1([^[:alnum:]_-]|\$)" <<< "$cmd"; }
commit=0; push=0
is commit && commit=1
is push && push=1
[ $((commit + push)) -gt 0 ] || exit 0

cd "${CLAUDE_PROJECT_DIR:-.}" 2>/dev/null || exit 0
[ -d applications ] || exit 0
git rev-parse --git-dir >/dev/null 2>&1 || exit 0

# --- the names --------------------------------------------------------------
# Leading token of every application folder, and of every company in a plan, which
# also gives its real spelling.
folders=$(ls applications 2>/dev/null | sed 's/[-_].*//' | tr 'A-Z' 'a-z')
spelled=$(find work -maxdepth 1 -name '*.json' ! -name '*.coverage.json' -exec \
            jq -r '.job?.company? // empty' {} + 2>/dev/null | awk '{print $1}')
companies=$(printf '%s\n%s\n' "$folders" "$(tr 'A-Z' 'a-z' <<< "$spelled")" \
            | grep -E '^[[:alnum:]]{2,}$' | sort -u)
[ -n "$companies" ] || exit 0

long=""; short=""
for c in $companies; do
  case " $(tr '\n' ' ' <<< "$STOPLIST") " in *" $c "*) continue ;; esac
  if [ ${#c} -ge 5 ]; then
    long="$long|$c"
  else
    real=$(grep -ixF -- "$c" <<< "$spelled" | sort -u | paste -sd'|' -)
    # No plan to give the spelling: try it capitalised and in capitals.
    short="$short|${real:-${c^}|${c^^}}"
  fi
done
long=${long#|}; short=${short#|}

# --- the check --------------------------------------------------------------
findings=""
add() { findings="$findings
  $1 - $2"; }

scan() {  # label, text
  local slug name
  while IFS= read -r slug; do
    [ -n "$slug" ] && grep -qxF -- "$slug" <<< "$companies" \
      && add "$1" "a path naming the application '$slug'"
  done < <(tr 'A-Z' 'a-z' <<< "$2" | grep -oE '(work|applications)/[a-z0-9]+' \
             | sed 's#.*/##' | sort -u)
  while IFS= read -r name; do
    [ -n "$name" ] && add "$1" "the word '$name'"
  done < <({ [ -n "$long" ] && grep -oiwE -- "$long" <<< "$2"
             [ -n "$short" ] && grep -owE -- "$short" <<< "$2"; } | sort -u)
}

if [ $commit -eq 1 ]; then
  # Paths are dropped from the command: building a CV and committing in one line
  # names a plan file without publishing it.
  scan "the commit command" "$(sed -E 's#[^[:space:]"]*(work|applications)/[^[:space:]"]*##g' <<< "$cmd")"
  while IFS= read -r -d '' f; do
    [ -f "$f" ] && scan "$f" "$(cat -- "$f")"
    # The staged copy can differ from the one on disk.
    scan "$f (staged)" "$(git show ":$f" 2>/dev/null)"
  done < <({ git ls-files -z -m -o --exclude-standard -- 'progress logs/'
             git diff -z --cached --name-only --diff-filter=d -- 'progress logs/'; } 2>/dev/null \
             | sort -zu)
fi

if [ $push -eq 1 ]; then
  scan "an unpushed commit message" \
    "$(git log HEAD --branches --not --remotes --format=%B 2>/dev/null)"
  scan "a log in an unpushed commit" \
    "$(git log HEAD --branches --not --remotes -p --format= -- 'progress logs/' 2>/dev/null \
       | grep '^+' | sed 's/^+//')"
fi

if [ -n "$findings" ]; then
  cat >&2 <<MSG
Blocked: this would publish a company name in a public repo.

github.com/noam3010/cv_optimizer is public, and so are its progress logs and commit
messages. Found:
$findings

Reword the mention - "the plan file for a commerce-operations role", "the employer" -
the way the rest of these logs already do, then try again. If it is in a commit that
was not pushed yet, that commit has to be amended: a later fix would still publish it.

If the name is meant to be public this time, say so and it can be allowed through.
MSG
  exit 2
fi

exit 0
