# CV Optimizer

Tailors a master CV to a specific job posting, and shows its work.

The point is not to generate a CV. It is to make a *small, defensible* change to
an existing one and leave a record of exactly what changed and why, so the person
sending it can check it in thirty seconds and defend every line in an interview.

## Built with Claude Code

The tool is the point, but so is the way it is built. Claude Code reads the
posting and writes the plan; a script applies it. Nothing reaches the CV that
was not written down first - the same discipline the output is trying to
demonstrate, applied to its own construction.

Postings are read through an MCP browser integration rather than pasted in.
Matching employer replies back to an application is designed for but not built
yet: that is what `company_domains` and `reference` are waiting on.

## How it works

The job is split in two, deliberately:

| Claude decides | The script applies |
|---|---|
| reads the posting, pulls out what it really asks for | finds the exact wording in the .docx |
| writes the new wording | rewrites it, keeping the original formatting |
| explains why each change is honest | renders the PDF and verifies the result |

Claude writes an **edit plan** - a JSON file quoting the exact text to replace,
the replacement, and the reason. Everything after that is mechanical. The CV that
gets sent and the change log that explains it come from the same plan, so they
cannot drift apart.

```
python optimize.py --plan work/acme.json
```

Produces one folder per application:

```
applications/acme-analytics-senior-data-analyst-2026-11-27/
    Name - CV.pdf     the tailored CV
    changes.txt       every edit: old line, new line, why
    job.md            structured record of the posting
    posting.txt       the posting's own text, copied from the plan's `posting`
```

## Recording an application after it was sent

Once a CV has gone out, its folder is a record of what was sent, so rebuilding
it would be wrong - the master moves on, and the folder would end up holding a
document nobody ever received. But `applied` and `outcome` still need to change
as the application progresses, and hand-editing `job.md` is how a false
`applied` date got in once: the file is generated, so anything typed into it is
erased by the next build.

`--record-only` closes that gap. It rewrites `job.md` and `changes.txt` from the
plan, leaves the PDF untouched, and refuses to run at all if the PDF is missing:

```
python optimize.py --plan work/acme.json --record-only
```

Edit the plan, not the record. The plan stays the single source of both.

Without `--record-only`, a plan with an `applied` date is refused if its PDF
already exists, so a sent CV cannot be overwritten by accident.

## Try it without a CV of your own

`sample/` is a complete worked example: a fictional person's CV built on the
same skeleton as the real one - the header inside a 1x3 table, dates reached by
a tab stop, sentences split across runs - plus a plan tailoring it to a job that
does not exist.

```
python optimize.py --plan sample/sample_plan.json \
                   --master sample/sample_cv.docx \
                   --applications sample/output \
                   --work sample/work
```

That writes `sample/output/helio-freight-business-intelligence-analyst-2026-11-29/`
and prints `3 edits, 1 moves, 2 pages`. Both generated folders are gitignored.
The sample counts as sent, so delete `sample/output/` before running it again.

The `changes.txt` it produces is the point of the whole tool - three edits and a
reordering, each with the reason, and an explicit list of what was *not* claimed:

```
SUMMARY
  - "automating reports and building dashboards"
  + "automating reporting pipelines and building dashboards"
    why: Same work, the posting's vocabulary. The posting asks for
         'scheduled reporting pipelines' three times; 'reports'
         understated work that was already pipeline work.

TECHNICAL SKILLS
  - "Python (pandas, NumPy, matplotlib), SQL, R, Excel"
  + "SQL, Python (pandas, NumPy, matplotlib), R, Excel"
    why: SQL is the posting's first hard requirement. Reordering
         puts it first on the line a screener reads; nothing is
         added or removed.

NOT CHANGED
    dbt: Appears 4x in the posting. Not on the CV, not added.
    Snowflake: Required. The CV has no warehouse experience beyond
      SQL; not implied.
    Team lead experience: Posting mentions mentoring juniors.
      Nothing on the CV supports it.

4 edits . 2 pages . no new claims
```

## What a plan looks like

Illustrative - the text quoted must match the master CV exactly:

```json
{
  "job": {
    "company": "Acme Analytics",
    "role": "Senior Data Analyst",
    "url": "https://...",
    "company_domains": ["acme.greenhouse.io"],
    "portal": "other",
    "submitted_via": "referral",
    "emphasis": ["reporting pipelines", "automation"],
    "gaps": ["dbt"]
  },
  "posting": "work/acme-posting.txt",
  "edits": [
    {
      "where": "Summary",
      "old": "automating reports and building dashboards",
      "new": "automating reporting pipelines and building dashboards",
      "why": "same work, the posting's vocabulary"
    }
  ],
  "moves": [
    {
      "where": "bullet order",
      "move": "Automated recurring reporting",
      "before": "Monitored cloud consumption",
      "why": "automation is the posting's first requirement"
    }
  ],
  "not_changed": [
    {"item": "dbt", "note": "appears 3x in the posting. Not on the CV, not added."}
  ]
}
```

`posting` is the path to a text file holding the ad word for word. It is copied
into the application folder, because postings disappear and the CV has to be
screened against what the employer wrote rather than a summary of it.

`company_domains` is unused today. It is there so a later step can match replies
in Gmail to the right application - replies come from `lever.co` or
`greenhouse.io`, rarely from the company's own domain.

`portal` says **where the application can be tracked**: `pracuj`, `linkedin` or
`other`. It is not the same question as `source`, which is prose about where the
posting was *found*. A posting found on a job board but applied for through the
employer's own form has no row on that board, so it belongs to `other`. The
daily check uses this to decide which rows to look for in the browser, so a plan
that omits it falls back to guessing from the `source` prose - and that guess is
a substring match, which mislabels any plan whose prose merely mentions another
board, even to rule it out.

`submitted_via` is the separate question of **how the application was actually
sent**: `linkedin`, `pracuj`, `company_site`, `email`, `referral`, `agency` or
`unknown`. Nothing reads it yet - it is a record, kept out of the roster display
on purpose. Keep it to those values so it stays countable later; the nuance
belongs in the `source` prose.

Write `unknown` rather than inferring. One application looked like it was sent by
e-mail, because the only message in Gmail was a reply to a recruiter - but the
recruiter had written from the company's ATS, so it had gone through the ATS and
the e-mail was the screening round. Guessing from circumstance is exactly what
the old `portal` label got wrong.

## The rules it enforces

- **Nothing new is claimed.** Edits reframe facts already on the CV in the
  posting's vocabulary. A requirement the CV genuinely does not meet is listed
  under NOT CHANGED, not quietly added.
- **The CV must not grow past its page limit.** Checked against the rendered PDF,
  not estimated.
- **Every edit must survive into the PDF.** Text that renders off the page counts
  as a failure.
- **Nothing changes that the log does not describe.** The original text plus the
  planned edits must reproduce the result exactly.

If any check fails, the run exits non-zero and says what is wrong. A CV that was
silently truncated is worse than no CV.

## Why `repair_gdocs_docx.py` exists

The master CV is written in Google Docs. Its .docx export breaks the layout in
three ways that are easy to miss:

1. The photo is anchored with square text wrapping, which pushes the name and
   contact block below it instead of beside it.
2. Right tab stops are written outside the text area, so the dates in Education
   and Courses fall off the page and **disappear entirely**.
3. Some paragraph measurements are written as fractions, which is invalid.

Only the first is visible at a glance. The second was found by converting the
export to PDF and diffing the extracted text against a known-good reference -
eight dates were missing. Run the repair on every fresh download:

```
python repair_gdocs_docx.py downloaded.docx master_cv.docx
```

## Editing .docx without wrecking it

Two things make this harder than find-and-replace, both handled in
`cvopt/docx_edit.py`:

- Word splits a sentence across several runs for no visible reason, so the text
  being replaced rarely sits in one of them. Matches are located in the
  paragraph's full text and written back into the runs they actually span, which
  is what preserves a bold label at the front of a bullet.
- Not every paragraph is a body paragraph. In this CV the name, tagline and
  contact block live inside a table, so anything walking only
  `document.paragraphs` silently cannot see them.

## Setup

```
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

LibreOffice is needed for PDF output, poppler (`pdfinfo`, `pdftotext`) for the
verification checks.

## Not in this repository

Personal data is gitignored: the real CV, and `applications/` - which records
where its author applied and when. `sample/` stands in for both, so the tool can
be run and demonstrated without them.

The sample CV is the real one with every personal string replaced and the photo
swapped for a placeholder. Three things had to be scrubbed that are invisible in
the document text, and are worth knowing about before publishing any .docx:

- the `mailto:` **hyperlink target** in `word/_rels/document.xml.rels`, which
  still held the real address after every visible string had been replaced;
- `customXML/item1.xml`, where Google Docs stores the **source document's id**
  and a roundtrip signature, base64-encoded;
- `word/media/`, the embedded photo.

This export carries no `docProps`, so there is no author metadata - but that is
a property of Google Docs' exporter, not something to assume of a .docx.

## License

MIT - see [LICENSE](LICENSE). Use it, change it, no warranty.

One caveat, in the spirit of the rest of this file. `sample/sample_cv.docx`
carries 31 embedded font files, Roboto among them, inherited from the Google
Docs export. Roboto is licensed Apache-2.0, which asks that its notice travel
with it. They are kept rather than stripped because the CV references Roboto
215 times: without them the document renders in a substituted font with
different metrics, the dates on the right tab stops shift, and the page count
can change - which would quietly break the one thing the sample exists to
demonstrate.
