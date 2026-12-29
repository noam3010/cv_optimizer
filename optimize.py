#!/usr/bin/env python3
"""Apply an edit plan to the master CV and produce one application folder.

    python optimize.py --plan work/acme.json

Claude writes the plan after reading the posting. This script applies it and
checks the result: every edit must land, and the PDF must not grow past the
page limit. If a check fails it says so and exits non-zero - a CV that was
silently truncated is worse than no CV.

Once an application has been sent, --record-only rewrites its job.md and
changes.txt from the plan and leaves the PDF alone, so an outcome can be
recorded without rebuilding the document that was already sent. A rebuild of a
sent application is refused: the folder has to keep what the employer received.
"""

import argparse
import json
import shutil
import sys
from pathlib import Path

from docx import Document

sys.path.insert(0, str(Path(__file__).resolve().parent))

from cvopt import coverage, outputs, plan as planlib
from cvopt.docx_edit import EditError, document_text, find_one, move_before, replace_text
from cvopt.render import (RenderError, layout_warnings, normalise, page_count,
                          text_of, to_pdf)


def apply_plan(document, plan):
    """Apply every edit, or raise before anything is written to disk.

    Every location is resolved first, against the CV as the plan author read
    it. Otherwise a move could not refer to a paragraph that an earlier edit
    had already reworded, and the plan would have to quote text that exists
    only part-way through its own application.
    """
    moves = []
    for n, move in enumerate(plan["moves"], 1):
        try:
            moves.append((find_one(document, move["move"], what=f"move {n} source"),
                          find_one(document, move["before"], what=f"move {n} target")))
        except EditError as exc:
            raise EditError(f"move {n}: {exc}") from exc

    applied = []
    for n, edit in enumerate(plan["edits"], 1):
        try:
            paragraph = find_one(document, edit["old"], what=f"edit {n} ({edit['where']})")
            replace_text(paragraph, edit["old"], edit["new"])
        except EditError as exc:
            raise EditError(f"edit {n} - {edit['where']}: {exc}") from exc
        applied.append(edit)

    for source, target in moves:
        move_before(source, target)
    return applied


def record_only(plan, job, folder):
    """Rewrite the record from the plan, without touching the sent CV.

    A sent application is a record of what was sent, so rebuilding its PDF
    would be wrong: the master may have moved on since, and the folder would
    then hold a document that was never sent. But the plan is still the single
    source of the record, so the way to correct `applied` or `outcome` is to
    regenerate the two text files from it and leave the PDF where it is.
    """
    final_pdf = folder / plan["output_name"]
    if not final_pdf.exists():
        sys.exit(f"nothing to record: {final_pdf} does not exist.\n"
                 "Build the application first, without --record-only.")

    before = final_pdf.stat()
    pages = page_count(final_pdf)
    outputs.write(folder / "changes.txt", outputs.changes_txt(plan, pages))
    outputs.write(folder / "job.md", outputs.job_md(job))

    after = final_pdf.stat()
    if (before.st_size, before.st_mtime) != (after.st_size, after.st_mtime):
        sys.exit(f"the PDF changed during a record-only run: {final_pdf}")

    print(f"{job['company']} - {job['role']}")
    print(f"  {folder / 'job.md'}  (rewritten)")
    print(f"  {folder / 'changes.txt'}  (rewritten)")
    print(f"  {final_pdf}  ({pages} pages, untouched)")
    print(f"\nRecord only. applied: {job['applied'] or '-'}, "
          f"outcome: {job['outcome']}. The CV was not rebuilt.")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--plan", required=True, help="edit plan JSON")
    parser.add_argument("--master", default="private/master_cv.docx")
    parser.add_argument("--applications", default="applications")
    parser.add_argument("--work", default="work")
    parser.add_argument("--record-only", action="store_true",
                        help="rewrite job.md and changes.txt from the plan and "
                             "leave the PDF alone - for recording that an "
                             "application was sent, or how it turned out")
    args = parser.parse_args(argv)

    root = Path(__file__).resolve().parent
    master = Path(args.master)
    if not master.is_absolute():
        master = root / master
    # --record-only never opens the master, and must keep working if it has
    # moved or changed since the application went out.
    if not args.record_only and not master.exists():
        sys.exit(f"master CV not found: {master}")

    try:
        plan = planlib.load(args.plan)
    except planlib.PlanError as exc:
        sys.exit(f"plan rejected: {exc}")

    job = plan["job"]
    folder = Path(args.applications)
    if not folder.is_absolute():
        folder = root / folder
    folder = folder / plan["folder"]
    work = Path(args.work)
    if not work.is_absolute():
        work = root / work
    work.mkdir(parents=True, exist_ok=True)

    if args.record_only:
        return record_only(plan, job, folder)

    # The master moves on after a CV goes out. Rebuilding would leave a folder
    # holding a document nobody received, under the name of the one they did.
    if job["applied"] and (folder / plan["output_name"]).exists():
        sys.exit(f"nothing written. This application was sent on {job['applied']}, "
                 f"and {folder / plan['output_name']} is the record of it.\n"
                 "To update its status, run again with --record-only.")

    # Resolved before anything is written, so a wrong path costs nothing.
    posting = None
    if plan.get("posting"):
        posting = Path(plan["posting"])
        if not posting.is_absolute():
            posting = root / posting
        if not posting.is_file() or not posting.read_text(encoding="utf8").strip():
            sys.exit(f"nothing written. The posting text is missing or empty: {posting}")

    document = Document(str(master))
    before = document_text(document)
    try:
        apply_plan(document, plan)
    except EditError as exc:
        sys.exit(f"nothing written. {exc}\n"
                 "The CV has changed since the plan was written, or the quoted "
                 "text is not exact. Re-read the master and rewrite that edit.")

    tailored_docx = work / f"{plan['folder']}.docx"
    document.save(str(tailored_docx))

    try:
        pdf = to_pdf(tailored_docx, folder)
    except RenderError as exc:
        sys.exit(f"PDF step failed: {exc}")

    final_pdf = folder / plan["output_name"]
    if pdf != final_pdf:
        shutil.move(str(pdf), str(final_pdf))

    pages = page_count(final_pdf)
    rendered = text_of(final_pdf)

    problems = []
    if pages > plan["max_pages"]:
        problems.append(f"the PDF is {pages} pages, limit is {plan['max_pages']}")
    if rendered is not None:
        haystack = normalise(rendered)
        for edit in plan["edits"]:
            if normalise(edit["new"]) not in haystack:
                problems.append(f"edit in {edit['where']} is not visible in the PDF")

    # Nothing may change that the change log does not describe. Applying the
    # same replacements to the original text must reproduce the result exactly.
    expected = before
    for edit in plan["edits"]:
        expected = expected.replace(edit["old"], edit["new"], 1)
    after = document_text(document)
    unexplained = (sorted(expected.split("\n")) != sorted(after.split("\n"))
                   if plan["moves"] else expected != after)
    if unexplained:
        problems.append("the CV changed in ways the plan does not describe")

    outputs.write(folder / "changes.txt", outputs.changes_txt(plan, pages))
    outputs.write(folder / "job.md", outputs.job_md(job))
    if posting:
        outputs.write(folder / "posting.txt", posting.read_text(encoding="utf8"))

    # Advisory only, and deliberately outside `problems`: whether the CV
    # answers the posting is a judgement, and a judgement must not decide
    # whether a file gets written. It lands in work/ because it quotes the
    # posting back and work/ is not committed.
    screen = coverage.report(job, rendered, plan["output_name"])
    screen_path = work / f"{plan['folder']}.coverage.json"
    screen_path.write_text(json.dumps(screen, indent=2, ensure_ascii=False) + "\n",
                           encoding="utf8")

    print(f"{job['company']} - {job['role']}")
    print(f"  {final_pdf}  ({pages} pages)")
    print(f"  {folder / 'changes.txt'}")
    print(f"  {folder / 'job.md'}")
    if posting:
        print(f"  {folder / 'posting.txt'}")
    else:
        print("  no posting.txt - the plan has no 'posting', so the ad's own text "
              "is not saved")
    print(f"  {tailored_docx}  (editable, kept out of the application folder)")
    note = coverage.summary(screen)
    print(f"  {screen_path}" + (f"  ({note})" if note else "  (nothing checked)"))

    # Advisory, like the coverage report and for the same reason: a stranded
    # word or a split section makes the PDF look careless, but it does not
    # make the CV wrong, so it must not decide whether the build passes. It is
    # printed every time because nobody finds these by reading changes.txt.
    layout = layout_warnings(final_pdf)
    if layout:
        print("\nLAYOUT - worth a look before sending:")
        for warning in layout:
            print(f"  - {warning}")

    if problems:
        sys.stdout.flush()  # keep the problem list below the file list
        print("\nPROBLEMS - do not send this yet:", file=sys.stderr)
        for problem in problems:
            print(f"  - {problem}", file=sys.stderr)
        return 1
    print(f"\n{len(plan['edits'])} edits, {len(plan['moves'])} moves, "
          f"{pages} pages. Read changes.txt before sending.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
