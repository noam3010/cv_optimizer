#!/usr/bin/env bash
# PostToolUse hook: ask for a recruiter screen after a CV is built.
#
# The third part of the screening design. coverage.py does the word matching
# and cv-screen does the judgement, but nothing fired the screen, so it only
# ran when someone remembered to ask. A CV went out unscreened because of it.
#
# Fires only when a Bash command actually built an application:
#   - the command ran optimize.py
#   - it was not a --record-only run, which rewrites the record and leaves the
#     PDF untouched, so there is nothing new to screen and a model call would
#     be wasted
#   - the run printed a job.md path under applications/, which it only does
#     once the build has succeeded
#
# Reads the hook payload on stdin and prints JSON asking Claude to run the
# screen. It never blocks: whether a CV answers a posting is a judgement, and
# the existing hard gates in optimize.py are the things that stop a send.

set -uo pipefail

payload=$(cat)

field() { printf '%s' "$payload" | jq -r "$1" 2>/dev/null || true; }

command_run=$(field '.tool_input.command // ""')

case "$command_run" in
  *optimize.py*) ;;
  *) exit 0 ;;
esac

case "$command_run" in
  *--record-only*) exit 0 ;;
esac

# The Bash tool has used more than one name for a command's output over time,
# so take whichever of these exists rather than assuming one.
output=$(field '[.tool_response.stdout?, .tool_response.output?, .tool_response.stderr?, .tool_response?]
                | map(select(type == "string")) | join("\n")')

# job.md has no spaces in its path; the PDF beside it does, which is why the
# folder is found from the record rather than from the document.
job_md=$(printf '%s' "$output" \
  | grep -oE '[^[:space:]]+/applications/[^[:space:]]+/job\.md' \
  | head -1)

[ -n "$job_md" ] || exit 0

folder=$(dirname "$job_md")
[ -d "$folder" ] || exit 0

jq -n --arg folder "$folder" '{
  systemMessage: ("CV built - screening " + ($folder | split("/") | last)),
  hookSpecificOutput: {
    hookEventName: "PostToolUse",
    additionalContext: ("A tailored CV was just built in " + $folder + ".\n" +
      "Run the cv-screen subagent on that folder now, before reporting the " +
      "build as finished or sending anything. Pass it the folder path and let " +
      "it follow its own definition, including the files it must not read. " +
      "Relay its verdict and the path to screen.md.\n" +
      "The screen is advisory: it reports and never edits the CV, and a " +
      "finding does not by itself mean the build failed.")
  }
}'
