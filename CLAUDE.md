# CLAUDE.md

Read `README.md` first. It explains what this tool is for, and the intent matters
more than the code: the point is not to generate a CV but to make a small,
*defensible* change to one and leave a record of exactly what changed and why.

This file holds the rules that the code does not state and a fresh session would
otherwise have to rediscover.

## The split the whole design rests on

**Claude writes the plan. The script applies it.** Claude reads the posting and
writes a JSON edit plan quoting the exact text to replace, the replacement, and
the reason. `optimize.py` does everything after that, mechanically.

Nothing reaches the CV that was not written down first. Do not edit the .docx
directly, do not hand-fix the PDF, and do not add a step that lets the model
write into the document. If you think that split should change, say so and argue
for it — do not route around it.

## Nothing new is ever claimed

Edits reframe facts already on the CV in the posting's vocabulary. A requirement
the CV genuinely does not meet goes in `not_changed`, not quietly into the
document. This is not a style preference: the author has to defend every line in
an interview.

`private/source_material.md` is the record of what actually happened, including
confirmed gaps. If the source material does not support a claim, it does not go
in — and absence from that file is not proof it never happened, so ask rather
than guess either way.

## This repo is public

`github.com` serves everything committed here. `.gitignore` keeps out `private/`
(the real CV, photo, contact details), `applications/` (where the author applied
and when) and `work/` (the plans).

`progress logs/` **is** tracked. A company name, CV text, e-mail address or phone
number must never appear in one. Write "the employer", "a commerce-operations
role". A PreToolUse hook blocks `git commit` and `git push` when a staged log
or the commit message names an employer; it can be fooled, so it is a backstop,
not the rule itself.

Before publishing any .docx, scrub what is invisible in the document text:
`word/_rels/document.xml.rels` (hyperlink targets — a `mailto:` survived every
visible replacement once), `customXML/item1.xml` (Google Docs' source id), and
`word/media/`.

## "It works" means `./check.sh` exits 0

Run it from the repo root, **alone** — `./check.sh && …` does not match the
pre-approval and will stop for permission. Use the `verify` skill before
committing any change to the Python code.

- **Never edit `check.sh` to make it pass,** and never relax a check to match
  what the code now does. If a check is genuinely wrong, say so and let the
  author decide.
- **Verify by reading the document, not the summary line.** The summary counts
  what the plan asked for, not what landed. Disabling the move loop entirely
  still printed `3 edits, 1 moves, 2 pages`.
- `coverletter.py` is tested with invented blocks (`sample/sample_letter_blocks.md`).
  The real ones live in `private/`, so their wording is not covered.

## A sent application is a record

Once a CV has gone out, its folder in `applications/` is the record of what was
received. **Never rebuild it** — the master has moved on, and a rebuild would
leave a folder holding a document nobody ever got. `optimize.py` refuses once the
plan has an `applied` date, so record the send as soon as it happens.
`coverletter.py` does the same for the letter, but reads the date from the folder's
`job.md`, so the letter is locked only after the `--record-only` run below.

To update `applied` or `outcome`, edit the plan and run
`optimize.py --plan … --record-only`, which rewrites `job.md` and `changes.txt`
and leaves the PDF alone. Never hand-edit `job.md` or `changes.txt`: they are
generated, so anything typed into them is erased by the next build. That is how a
false `applied` date got in once.

An `applied` date in a plan is not proof the application was submitted, and a
built folder proves only that it was built. Confirm in the employer's system
before reporting an application as sent.

## Plan conventions that bite

- **Two edits must never touch the same line.** Every edit's `new` text has to
  appear verbatim in the rendered PDF (`optimize.py:163-165`). When a second edit
  rewrites part of what the first one produced, the first no longer appears
  verbatim and the build fails with "edit in … is not visible in the PDF" — even
  though both edits landed. Merge them into one edit.
- `old` must match the master CV **exactly**, including the odd run splits and
  spacing. Word splits sentences across runs; `cvopt/docx_edit.py` handles that,
  but the quoted string still has to be right.
- Save the ad word for word as `work/<name>-posting.txt` and point the plan's
  top-level `posting` at it. Do it while reading the ad: postings vanish, and
  `cv-screen` judges the CV against that text.
- In a **letter** plan, `company` is the everyday name, not the formal one: "Acme",
  not "Acme Strategic Solutions". The same goes for the `hook`. A full formal name
  makes the letter read as machine-written. The CV plan keeps the full name.
- `portal` (`pracuj` | `linkedin` | `other`) says **where the application can be
  tracked**, which is not where the posting was found. Applied through the
  employer's own form? `other`, whatever board it came from. Omitting it makes
  the daily check guess by substring and mislabel.
- `submitted_via` says **how it was actually sent**. Write `unknown` rather than
  inferring from circumstance; an e-mail in Gmail can be a screening round inside
  an ATS, not the submission.
- `company_domains` is unused today — it is there for matching employer replies
  back to an application later.

## Screening

After a successful build a hook asks for the `cv-screen` subagent. It reads the
PDF the way a recruiter will and reports what the posting asked for that the CV
does not evidence. It is advisory and never edits anything. Honour the files it
is told not to read — its value comes from not having seen the author's
reasoning.

## Working here

Every request re-sends the whole conversation, so a session costs its context
size times its number of requests. Clear at task seams. A `UserPromptSubmit` hook
reports the size and suggests a wrap-up past 250K/450K/600K; it only ever
suggests, and only the author can run `/clear`.

Prefer delegating bulky reading to a subagent over pulling it into the main
session. Do not read all of `work/` or `applications/` to answer a question about
one of them.

## Layout

```
optimize.py              plan -> edited .docx -> PDF -> job.md + changes.txt
coverletter.py           the letter, from its own plan
repair_gdocs_docx.py     run on every fresh Google Docs export (see README)
cvopt/plan.py            plan parsing and validation
cvopt/docx_edit.py       run-spanning find and replace; tables, not just body
cvopt/render.py          PDF rendering
cvopt/coverage.py        mechanical check of posting words against the PDF
cvopt/outputs.py         output paths and naming
check.sh                 the end-to-end gate
sample/                  runnable worked example, no personal data
```

Needs LibreOffice for PDF output and poppler (`pdfinfo`, `pdftotext`) for the
checks.
