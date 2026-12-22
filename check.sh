#!/usr/bin/env bash
# What "it works" means for this repo: the sample application still builds
# end to end, and the edits and the reordering it describes are really there
# in the document it produced. Run it alone - ./check.sh.
#
# Everything is written to a temporary directory, so verifying never leaves
# anything behind in the repo.
#
# Why the checks read the produced .docx instead of trusting the summary
# line: the summary counts what the plan asked for, not what landed. With a
# move in the plan, optimize.py's own "unexplained change" guard compares
# sorted lines, and sorting discards order - the one thing a move changes.
# Disabling the move loop entirely still printed "3 edits, 1 moves, 2 pages".

set -u

cd "$(dirname "$0")" || exit 1

PY=.venv/bin/python
[ -x "$PY" ] || { echo "verify FAILED: no $PY - create the venv first"; exit 1; }

TMP=$(mktemp -d) || exit 1
trap 'rm -rf "$TMP"' EXIT

pass=0
fail=0
ok()   { echo "  ok   - $1"; pass=$((pass+1)); }
bad()  { echo "  FAIL - $1"; fail=$((fail+1)); }

# --- the sample application, built end to end ----------------------------
out=$("$PY" optimize.py --plan sample/sample_plan.json \
                        --master sample/sample_cv.docx \
                        --applications "$TMP/output" \
                        --work "$TMP/work" 2>&1)
code=$?

if [ $code -eq 0 ]; then
    ok "the sample application builds"
else
    bad "the sample application builds (exit $code)"
    echo "$out" | sed 's/^/         /'
fi

summary=$(echo "$out" | tail -n 1)
want="3 edits, 1 moves, 2 pages. Read changes.txt before sending."
[ "$summary" = "$want" ] && ok "the plan is still 3 edits, 1 move, 2 pages" \
                         || bad "the plan is still 3 edits, 1 move, 2 pages (got '$summary')"

# --- the three deliverables ----------------------------------------------
folder="$TMP/output/helio-freight-business-intelligence-analyst-2026-11-29"
built="$TMP/work/helio-freight-business-intelligence-analyst-2026-11-29.docx"

[ -d "$folder" ] && ok "the application folder is named after the job" \
                 || bad "the application folder is named after the job"

# The sample CV is the real one with every personal string replaced. If the
# master is ever swapped back for the real document, this name changes.
[ -s "$folder/Dana Keller - CV.pdf" ] && ok "a non-empty PDF for the sample person" \
                                      || bad "a non-empty PDF for the sample person"

[ -s "$folder/changes.txt" ] && ok "changes.txt was written" \
                             || bad "changes.txt was written"

[ -s "$folder/job.md" ] && ok "job.md was written" \
                        || bad "job.md was written"

# changes.txt is the point of the tool, and the NOT CHANGED section is the
# point of changes.txt: what the CV does not claim.
grep -q '^NOT CHANGED$' "$folder/changes.txt" 2>/dev/null \
    && ok "changes.txt still says what was not claimed" \
    || bad "changes.txt still says what was not claimed"

# --- what actually landed in the document --------------------------------
cat > "$TMP/landed_probe.py" <<'PY'
import sys
from docx import Document
from cvopt.docx_edit import document_text

lines = [l.strip() for l in document_text(Document(sys.argv[1])).split("\n")]

def index_of(needle):
    for i, line in enumerate(lines):
        if needle in line:
            return i
    return -1

# Each edit's new wording must be in the document, and the old wording gone.
edits = [
    ("automating reporting pipelines and building dashboards",
     "automating reports and building dashboards"),
    ("Automated recurring Excel reporting pipelines using Python",
     "Automated recurring Excel reporting tasks using Python"),
    ("SQL, Python (pandas, NumPy, matplotlib), R, Excel",
     "Python (pandas, NumPy, matplotlib), SQL, R, Excel"),
]
for new, old in edits:
    print(f"edit\t{int(index_of(new) != -1 and index_of(old) == -1)}\t{new[:44]}")

# The move: the reporting bullet must now sit above the cloud bullet.
a = index_of("Automated recurring Excel reporting pipelines")
b = index_of("Monitored cloud consumption data")
print(f"move\t{int(a != -1 and b != -1 and a < b)}\tthe reporting bullet sits above the cloud bullet")
PY

if [ -s "$built" ]; then
    probe=$(PYTHONPATH=. "$PY" "$TMP/landed_probe.py" "$built" 2>&1)
    results=$(echo "$probe" | grep -c $'^\(edit\|move\)\t')
    if [ "$results" -ne 4 ]; then
        bad "the document could not be inspected ($results of 4 results)"
        echo "$probe" | sed 's/^/         /' | tail -n 5
    else
        while IFS=$'\t' read -r kind good what; do
            case "$kind" in
                edit) label="the edit landed: \"$what…\"" ;;
                move) label="$what" ;;
                *)    continue ;;
            esac
            [ "$good" = "1" ] && ok "$label" || bad "$label"
        done < <(echo "$probe" | grep $'^\(edit\|move\)\t')
    fi
else
    bad "the editable .docx was kept in work/"
fi

# --- verdict --------------------------------------------------------------
if [ $fail -eq 0 ]; then
    echo "verify passed: $pass checks"
    exit 0
fi
echo "verify FAILED: $fail of $((pass+fail)) checks"
exit 1
