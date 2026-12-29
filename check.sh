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

[ -s "$folder/posting.txt" ] && ok "the posting's own text was kept" \
                             || bad "the posting's own text was kept"

# The screener reads job.md, so the author's reasoning must not be in it.
if grep -q '^MY READ$' "$folder/changes.txt" 2>/dev/null \
   && [ -s "$folder/job.md" ] && ! grep -q 'My read' "$folder/job.md"; then
    ok "the author's reasoning is in changes.txt, not job.md"
else
    bad "the author's reasoning is in changes.txt, not job.md"
fi

# --- what must be refused --------------------------------------------------
# Everything above shows that a good plan builds. These show that a bad one
# does not. Each must exit non-zero AND give its own reason, so that a crash
# for some other cause cannot pass as a refusal.
cat > "$TMP/bad_plans.py" <<'PY'
import copy, json, sys
from pathlib import Path

out = Path(sys.argv[1])
good = json.loads(Path("sample/sample_plan.json").read_text(encoding="utf8"))

def write(name, change):
    plan = copy.deepcopy(good)
    change(plan)
    (out / f"{name}.json").write_text(json.dumps(plan), encoding="utf8")

def too_long(plan):
    plan["max_pages"] = 1

def ambiguous(plan):
    plan["edits"][0].update(old="Python", new="Python 3")

# The second edit rewrites what the first produced, so the first edit's
# wording never reaches the PDF.
def invisible(plan):
    first = plan["edits"][0]
    plan["edits"].append({**first, "old": first["new"], "new": "building dashboards"})

write("too-long", too_long)
write("ambiguous", ambiguous)
write("invisible", invisible)

# A good plan, for the probe below: the guard compares differently without moves.
write("stray-no-moves", lambda plan: plan.update(moves=[]))
PY
"$PY" "$TMP/bad_plans.py" "$TMP" || bad "the bad plans could not be written"

# Separate folders, so they can run side by side.
for name in too-long ambiguous invisible; do
    (
        "$PY" optimize.py --plan "$TMP/$name.json" --master sample/sample_cv.docx \
            --applications "$TMP/$name/output" --work "$TMP/$name/work" \
            > "$TMP/$name.log" 2>&1
        echo $? > "$TMP/$name.code"
    ) &
done

# No bad plan here: the fault is a change the plan never asked for. The probe
# runs the real optimize.py, but rewords one more line after the plan is applied.
cat > "$TMP/stray_probe.py" <<'PY'
import sys
import optimize
from cvopt.docx_edit import find_one, replace_text

apply_plan = optimize.apply_plan

def apply_plan_and_stray(document, plan):
    applied = apply_plan(document, plan)
    old = "Monitored cloud consumption data"
    replace_text(find_one(document, old), old, "Managed cloud consumption data")
    return applied

optimize.apply_plan = apply_plan_and_stray
sys.exit(optimize.main())
PY
cp sample/sample_plan.json "$TMP/stray-moves.json"
for name in stray-moves stray-no-moves; do
    (
        PYTHONPATH=. "$PY" "$TMP/stray_probe.py" --plan "$TMP/$name.json" \
            --master sample/sample_cv.docx \
            --applications "$TMP/$name/output" --work "$TMP/$name/work" \
            > "$TMP/$name.log" 2>&1
        echo $? > "$TMP/$name.code"
    ) &
done
wait

refused() {  # name, the reason it must give, label
    if [ "$(cat "$TMP/$1.code" 2>/dev/null)" = "1" ] && grep -q "$2" "$TMP/$1.log"; then
        ok "$3"
    else
        bad "$3"
        tail -n 4 "$TMP/$1.log" 2>/dev/null | sed 's/^/         /'
    fi
}
refused too-long  "the PDF is 2 pages, limit is 1" "a CV over the page limit is refused"
refused ambiguous "is ambiguous"                   "an edit matching two places is refused"
refused invisible "is not visible in the PDF"      "an edit missing from the PDF is refused"
refused stray-moves    "changed in ways the plan does not describe" "an unplanned change is refused (plan with moves)"
refused stray-no-moves "changed in ways the plan does not describe" "an unplanned change is refused (plan without moves)"

# The sample plan has an `applied` date, so building it again is a rebuild of
# a sent application.
pdf="$folder/Dana Keller - CV.pdf"
sum_before=$(cksum < "$pdf" 2>/dev/null)
"$PY" optimize.py --plan sample/sample_plan.json --master sample/sample_cv.docx \
    --applications "$TMP/output" --work "$TMP/work" > "$TMP/resend.log" 2>&1
echo $? > "$TMP/resend.code"
refused resend "is the record of it" "rebuilding a sent CV is refused"
[ -n "$sum_before" ] && [ "$sum_before" = "$(cksum < "$pdf" 2>/dev/null)" ] \
    && ok "the sent PDF was left untouched" \
    || bad "the sent PDF was left untouched"

# --- the cover letter -----------------------------------------------------
# The company in the second plan is written the formal way, and the letter
# names it the everyday way, because that is how the mistake looks in real life.
mkdir -p "$TMP/letters"
cat > "$TMP/letter_plans.py" <<'PY'
import json, sys
from pathlib import Path

tmp = Path(sys.argv[1])
letter = json.loads(Path("sample/sample_letter.json").read_text(encoding="utf8"))
(tmp / "work/other.json").write_text(json.dumps(
    {"job": {"company": "Marlow Bank Polska S.A. (Tidewell Strategic Solutions)"}}), encoding="utf8")

def write(name, **changes):
    (tmp / "letters" / f"{name}.json").write_text(
        json.dumps({**letter, **changes}), encoding="utf8")

write("from-plan", hook="I keep a marlow on my desk, and admire Marlow and Tidewell.")
write("from-list", company="Helio Freight Solutions",
      hook="I have long admired Nordwind Logistics.")
write("ordinary", hook="I keep a marlow on my desk.")
PY
"$PY" "$TMP/letter_plans.py" "$TMP" || bad "the letter plans could not be written"

letter() {  # name, plan
    "$PY" coverletter.py --plan "$2" --blocks sample/sample_letter_blocks.md \
        --applications "$TMP/output" --work "$TMP/work" > "$TMP/$1.log" 2>&1
    echo $? > "$TMP/$1.code"
}
letter from-plan "$TMP/letters/from-plan.json"
letter from-list "$TMP/letters/from-list.json"
refused from-plan "names 'Marlow'" "a letter naming a company from another plan is refused"
refused from-plan "names 'Tidewell'" "a letter naming a company by its short name is refused"
refused from-list "names 'Nordwind Logistics'" "a letter naming a company on the list is refused"
grep -q "people just say 'Helio Freight'" "$TMP/from-list.log" \
    && ok "a long company name gets a shorter one suggested" \
    || bad "a long company name gets a shorter one suggested"
[ ! -e "$folder/Cover Letter.pdf" ] && [ ! -e "$folder/cover_letter.txt" ] \
    && ok "a refused letter leaves nothing in the folder" \
    || bad "a refused letter leaves nothing in the folder"

# The application counts as sent, but it has no letter yet, so there is
# nothing to protect and the first one builds.
letter good "$TMP/letters/ordinary.json"
if [ "$(cat "$TMP/good.code")" = "0" ] && [ -s "$folder/Cover Letter.pdf" ] \
   && grep -q "To Helio Freight Hiring Manager" "$folder/cover_letter.txt" 2>/dev/null; then
    ok "a good letter builds, and an ordinary word is not taken for a company"
else
    bad "a good letter builds, and an ordinary word is not taken for a company"
    tail -n 4 "$TMP/good.log" | sed 's/^/         /'
fi

sum_before=$(cat "$folder/Cover Letter.pdf" "$folder/cover_letter.txt" 2>/dev/null | cksum)
letter reletter sample/sample_letter.json
refused reletter "is the record of it" "rebuilding a sent letter is refused"
[ "$sum_before" = "$(cat "$folder/Cover Letter.pdf" "$folder/cover_letter.txt" 2>/dev/null | cksum)" ] \
    && ok "the sent letter was left untouched" \
    || bad "the sent letter was left untouched"

# --- verdict --------------------------------------------------------------
if [ $fail -eq 0 ]; then
    echo "verify passed: $pass checks"
    exit 0
fi
echo "verify FAILED: $fail of $((pass+fail)) checks"
exit 1
