#!/usr/bin/env bash
# UserPromptSubmit hook: report the context size and, past a threshold, ask for
# a wrap-up so the session can be cleared.
#
# Why this exists: every request re-sends the whole conversation, so the cost of
# a session is its context size multiplied by its number of requests. Session
# 309fee34 (2026-12-03) ran 677 requests while context grew 44K -> 710K and was
# never cleared: 266.7M cache-read tokens, a whole allowance in 2h10m. The 409
# requests above 300K context were 81% of that spend.
#
# Why UserPromptSubmit and not PostToolUse: this fires once when Noam types,
# which is both the cheapest place to check and the moment he is most likely to
# be between tasks rather than mid tool-chain. A hook cannot see task
# boundaries, and clearing mid-task is worse than not clearing - so this only
# ever suggests, and the phrasing leaves the judgement with him.
#
# Why thresholds this low: the wrap-up is itself charged at the context size it
# runs at. ~25 requests at 250K is ~6M tokens; the same wrap-up at 700K is
# ~17M. Warning late makes the rescue expensive.
#
# It never blocks, and it stays silent below the first threshold - the injected
# text is itself context that is then re-read by every later request, so it
# fires once per band and no more.

set -uo pipefail

payload=$(cat)

field() { printf '%s' "$payload" | jq -r "$1" 2>/dev/null || true; }

session_id=$(field '.session_id // ""')
transcript=$(field '.transcript_path // ""')

# transcript_path is the documented source, but it has not been verified on this
# install, so fall back to the newest transcript for this project rather than
# going silent. Both can be absent on the very first prompt of a session.
if [ -z "$transcript" ] || [ ! -f "$transcript" ]; then
  # Claude Code replaces every non-alphanumeric character with a dash, not just
  # the slashes: cv_optimizer becomes cv-optimizer. Replacing only "/" built a
  # directory name that does not exist, and the fallback went silently dead.
  slug=$(printf '%s' "${CLAUDE_PROJECT_DIR:-$PWD}" | sed 's|[^a-zA-Z0-9]|-|g')
  dir="$HOME/.claude/projects/$slug"
  transcript=$(ls -t "$dir"/*.jsonl 2>/dev/null | head -1)
fi
[ -n "$transcript" ] && [ -f "$transcript" ] || exit 0

# The last request's input is the current context. Read the file backwards so
# this stays O(1) as the transcript grows - head -1 closes the pipe on the first
# match. -R + fromjson? skips a partially written final line instead of erroring.
context=$(tac "$transcript" 2>/dev/null \
  | jq -Rr 'fromjson? | select(.message.usage) | .message.usage
            | ((.cache_read_input_tokens // 0)
             + (.cache_creation_input_tokens // 0)
             + (.input_tokens // 0))' 2>/dev/null \
  | head -1)

case "$context" in
  ''|*[!0-9]*) exit 0 ;;
esac

if   [ "$context" -ge 600000 ]; then band=3
elif [ "$context" -ge 450000 ]; then band=2
elif [ "$context" -ge 250000 ]; then band=1
else exit 0
fi

# Fire once per band. Kept out of the repo: this is public, and the state is
# per-session noise rather than project history.
state_dir="${XDG_CACHE_HOME:-$HOME/.cache}/claude-context-budget"
mkdir -p "$state_dir" 2>/dev/null || exit 0
state_file="$state_dir/${session_id:-unknown}"
last=$(cat "$state_file" 2>/dev/null || echo 0)
case "$last" in ''|*[!0-9]*) last=0 ;; esac
[ "$band" -gt "$last" ] || exit 0
printf '%s' "$band" > "$state_file" 2>/dev/null || true

# Old sessions' state files are never read again; keep the directory from
# growing without bound.
find "$state_dir" -type f -mtime +7 -delete 2>/dev/null || true

k=$((context / 1000))

case "$band" in
  1) msg="Context ${k}K. A good moment to /wrap-up and /clear, if you are between tasks."
     ask="Context has reached ${k}K tokens. Every request re-sends all of it, so cost now grows with each exchange.
If Noam is between tasks, say so in one line and offer to run the wrap-up so he can /clear. Do not interrupt work in progress, and do not run the wrap-up unless he asks for it." ;;
  2) msg="Context ${k}K. Wrap up soon - the wrap-up gets more expensive the longer it waits."
     ask="Context has reached ${k}K tokens. A wrap-up from here already costs roughly 25 requests at this size.
Tell Noam the number, recommend wrapping up at the next natural seam, and offer to do it now. Still his call - if he is mid-task, finish the task first." ;;
  3) msg="Context ${k}K. Clear now; a wrap-up here costs ~15M tokens."
     ask="Context has reached ${k}K tokens, which is where session 309fee34 exhausted a full allowance.
Recommend plainly that Noam wraps up and runs /clear before continuing, and give the number. If he is mid-task, say what must finish first. You cannot run /clear yourself - he has to type it." ;;
esac

jq -n --arg msg "$msg" --arg ask "$ask" '{
  systemMessage: $msg,
  hookSpecificOutput: {
    hookEventName: "UserPromptSubmit",
    additionalContext: $ask
  }
}'
