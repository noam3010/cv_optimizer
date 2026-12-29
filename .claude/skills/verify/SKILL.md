---
name: verify
description: Check that a change to this repo still works, by building the sample application end to end and confirming the edits and the reordering really landed in the document. Use before committing any change to the Python code.
allowed-tools: Bash(./check.sh)
---

# Verify a change to cv_optimizer

"It works" here means: **`./check.sh` exits 0.**

Run it from the repo root, on its own:

```
./check.sh
```

Run it alone - `./check.sh && something` does not match the pre-approval above
and will stop for permission.

It builds `sample/` through `optimize.py` into a temporary directory, then
reads the document that came out: the three edits must be present with the old
wording gone, and the moved bullet must really sit above its target. It then
tries five things that must be refused: a CV over the page limit, an edit that
matches two places, an edit missing from the PDF, a change the plan does not
describe, and a rebuild of a sent CV. Last, it builds an invented cover letter,
and checks that one naming another company is refused, and so is a rebuild of a
sent one. It cleans up after itself, so verifying
never dirties the tree.

## If it fails

Report which checks failed and fix the code. **Never edit `check.sh` to make it
pass** - and never relax a check to match what the code now does. If a check is
genuinely wrong, say so and let the author decide.

## Not covered

- The real cover letter blocks, which live in `private/` and are not committed.
  `coverletter.py` is checked with the invented ones in `sample/`.
- Anything in `private/`, `work/` or `applications/` - all gitignored, all
  personal.
