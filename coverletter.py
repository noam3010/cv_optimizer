#!/usr/bin/env python3
"""Assemble a cover letter for one application, and refuse to ship a wrong one.

The CV tool edits a document. This one assembles a letter from blocks the
author wrote, because a cover letter has no long-lived master to edit - only a
header, an opener, a middle chosen per role family, and a closer.

The point of the tool is not the assembly. It is the checks. The failure that
actually happens with cover letters is sending one company's letter to another
company, so a letter naming any employer other than this one does not get
written at all.

    python coverletter.py --plan work/acme-letter.json

Writes into the same application folder as the CV:

    Cover Letter.pdf     to attach
    cover_letter.txt     to paste into a web form, which many portals want
                         instead of a file

Once the application has been sent, its letter is not rebuilt: the folder has
to keep what the employer received.
"""

import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Pt, Inches

from cvopt.render import RenderError, normalise, page_count, text_of, to_pdf

BLOCKS = "private/cover_letter_blocks.md"
RIGHT = ">> "   # line prefix in the blocks file: align this line right
PLACEHOLDER = re.compile(r"\{[a-z_]+\}")

# The companies a letter must not name, unless one of them is the addressee,
# come from the CV plans in work/ and from the blocks file's "do not name"
# section, which adds the ones no plan knows: past employers, older letters.
# They are deliberately not listed here: this repository is public, and which
# companies were applied to is not. See the same reasoning in .gitignore for
# `applications/`.
DO_NOT_NAME = "do not name"

# A plan holds the formal name, a letter uses the everyday one: "Acme Bank
# Polska S.A." and "Acme Strategic Solutions" are both written "Acme". These
# words are dropped from the front and the end, but never the last one left.
LEGAL_FORM = re.compile(r"\b(?:Sp\. ?z ?o\. ?o\.|S\.A\.|GmbH|Ltd\.?|Inc\.?)(?!\w)")
LEADING = {"the", "a", "bank", "grupa"}
TRAILING = {"&", "agriscience", "bank", "business", "center", "company",
            "consulting", "digital", "energia", "gaz", "global", "group", "holding",
            "i", "industries", "international", "poland", "polska", "services",
            "software", "solutions", "strategic", "technologies"}


class LetterError(Exception):
    pass


def read_blocks(path):
    """Parse the '## name' sections of the blocks file."""
    text = Path(path).read_text(encoding="utf8")
    blocks, name, lines = {}, None, []
    for line in text.splitlines():
        if line.startswith("# "):           # a top-level heading ends the blocks
            if name:
                blocks[name] = "\n".join(lines).strip("\n")
            name, lines = None, []
        elif line.startswith("## "):
            if name:
                blocks[name] = "\n".join(lines).strip("\n")
            name, lines = line[3:].strip().lower(), []
        elif name is not None:
            lines.append(line)
    if name:
        blocks[name] = "\n".join(lines).strip("\n")

    for required in ("header", "opener", "closer"):
        if not blocks.get(required):
            raise LetterError(f"{path} has no '{required}' block")
    if not any(k.startswith("middle:") for k in blocks):
        raise LetterError(f"{path} defines no 'middle: <variant>' block")
    return blocks


def names_of(company):
    """Every name a letter might use for the company in a plan, main one first.

    "Acme Polska S.A. (Bolt, Acme Labs)" gives Acme, Bolt and Acme Labs.
    """
    names = []
    for part in re.split(r"[(),]", LEGAL_FORM.sub("", company)):
        words = part.split()
        while len(words) > 1 and words[0].lower() in LEADING:
            words.pop(0)
        while len(words) > 1 and words[-1].lower() in TRAILING:
            words.pop()
        name = " ".join(words)
        if name and name not in names:
            names.append(name)
    return names


def companies_in_plans(work):
    """The company of every CV plan in the work folder."""
    companies = set()
    for path in sorted(work.glob("*.json")):
        if path.name.endswith(".coverage.json"):
            continue
        try:
            job = json.loads(path.read_text(encoding="utf8")).get("job")
        except (json.JSONDecodeError, AttributeError):
            print(f"warning: {path} could not be read, so its company is not "
                  "checked for.", file=sys.stderr)
            continue
        if isinstance(job, dict) and job.get("company"):
            companies.add(job["company"])
    return sorted(companies)


def mentions(name, text):
    """Each place `text` holds `name` as whole words, as written there."""
    return re.findall(rf"(?<!\w){re.escape(name)}(?!\w)", text, re.IGNORECASE)


def others(companies, target):
    """The names in `companies` that do not belong to the addressee."""
    result = set()
    for company in companies:
        names = names_of(company)
        # The addressee's own plan: its other names are the addressee too.
        if names and (mentions(names[0], target) or mentions(target, names[0])):
            continue
        result.update(n for n in names
                      if not mentions(n, target) and not mentions(target, n))
    return sorted(result)


def sent_on(folder):
    """The date in the folder's job.md on which it was sent, or ""."""
    record = folder / "job.md"
    if not record.exists():
        return ""
    found = re.search(r'^applied: *"?([^"\n]*)', record.read_text(encoding="utf8"),
                      re.MULTILINE)
    return found.group(1).strip() if found else ""


def assemble(blocks, plan):
    """Build the letter text. Every word here came from the blocks file."""
    variant = plan["variant"]
    key = f"middle: {variant}"
    if key not in blocks:
        available = sorted(k.split(": ", 1)[1] for k in blocks if k.startswith("middle:"))
        raise LetterError(
            f"no middle block for variant '{variant}'. Available: {', '.join(available)}"
        )

    parts = [blocks["header"], blocks["opener"], blocks[key]]
    if plan.get("hook"):
        parts.append(plan["hook"].strip())
    parts.append(blocks["closer"])
    # A postscript sits after the sign-off, which is where a Polish employer's
    # mandatory data-processing clause belongs. Same status as the hook: the
    # plan supplies it, the checks below see it like any other line.
    if plan.get("postscript"):
        parts.append(plan["postscript"].strip())

    filled = "\n\n".join(parts)
    return (filled
            .replace("{date}", plan["date"])
            .replace("{company}", plan["company"])
            .replace("{role}", plan["role"]))


def plain(text):
    """The letter as it will be read: alignment markers stripped.

    This is what goes in the .txt for pasting into a web form, and what the
    checks run against - a marker must never be mistaken for content.
    """
    return "\n".join(line[len(RIGHT):] if line.startswith(RIGHT) else line
                     for line in text.splitlines())


def build_docx(text, path):
    """Match the author's own letters: Arial 11pt, 1 inch margins, date and
    addressee right-aligned, everything else left."""
    document = Document()
    style = document.styles["Normal"]
    style.font.name = "Arial"
    style.font.size = Pt(11)
    for section in document.sections:
        section.top_margin = section.bottom_margin = Inches(1.0)
        section.left_margin = section.right_margin = Inches(1.0)

    blocks = text.split("\n\n")
    for b, block in enumerate(blocks):
        lines = block.split("\n")
        for n, line in enumerate(lines):
            para = document.add_paragraph()
            # Lines inside a block sit together; the gap goes after the block.
            last_of_block = n == len(lines) - 1
            para.paragraph_format.space_after = Pt(10 if last_of_block else 0)
            if line.startswith(RIGHT):
                para.alignment = WD_ALIGN_PARAGRAPH.RIGHT
                line = line[len(RIGHT):]
            para.add_run(line)
    document.save(str(path))


def check(text, rendered, pages, plan):
    """What must be true before this is allowed to leave the machine."""
    problems = []

    leftover = PLACEHOLDER.findall(text)
    if leftover:
        problems.append(f"unfilled placeholder(s): {', '.join(sorted(set(leftover)))}")

    # Normalised, because a PDF wraps lines wherever it likes and a raw
    # substring check would fail on a letter that is perfectly correct.
    original = normalise(rendered or text)
    haystack = original.lower()
    if normalise(plan["company"]).lower() not in haystack:
        problems.append(f"the letter never names {plan['company']}")
    if normalise(plan["role"]).lower() not in haystack:
        problems.append(f"the letter never names the role '{plan['role']}'")

    target = plan["company"].lower()
    for other in plan.get("_do_not_name", ()):
        if other.lower() in target or target in other.lower():
            continue
        if re.search(rf"\b{re.escape(other.lower())}\b", haystack):
            problems.append(
                f"names '{other}' - this letter is addressed to {plan['company']}"
            )
    for other in plan.get("_other_companies", ()):
        # Some companies are called after an ordinary word. In lower case it is
        # the word, unless the company writes itself that way.
        if any(found == other or found != found.lower()
               for found in mentions(other, original)):
            problems.append(
                f"names '{other}' - this letter is addressed to {plan['company']}"
            )

    limit = plan.get("max_pages", 1)
    if pages and pages > limit:
        problems.append(f"the PDF is {pages} pages, limit is {limit}")

    return problems


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--plan", required=True, help="letter plan JSON")
    parser.add_argument("--blocks", default=BLOCKS)
    parser.add_argument("--applications", default="applications")
    parser.add_argument("--work", default="work")
    args = parser.parse_args(argv)

    root = Path(__file__).resolve().parent

    def rooted(value):
        path = Path(value)
        return path if path.is_absolute() else root / path

    try:
        plan = json.loads(Path(args.plan).read_text(encoding="utf8"))
    except json.JSONDecodeError as exc:
        sys.exit(f"plan rejected: not valid JSON: {exc}")

    for field in ("company", "role", "variant", "folder"):
        if not plan.get(field):
            sys.exit(f"plan rejected: '{field}' is required")
    plan.setdefault("date", date.today().strftime("%d.%m.%Y"))
    plan.setdefault("output_name", "Cover Letter.pdf")

    try:
        blocks = read_blocks(rooted(args.blocks))
        text = assemble(blocks, plan)
    except (LetterError, OSError) as exc:
        sys.exit(f"nothing written. {exc}")

    guard = [line.strip() for line in blocks.get(DO_NOT_NAME, "").splitlines()
             if line.strip() and " " not in line.strip()[:1]]
    # Lines of prose in that section are skipped: only short, single-line
    # entries count as company names.
    plan["_do_not_name"] = [g for g in guard if len(g) < 40 and not g.endswith(".")]

    folder = rooted(args.applications) / plan["folder"]
    if not folder.exists():
        sys.exit(f"nothing written. no application folder at {folder}\n"
                 "Build the CV for this application first, so both land together.")
    final_pdf = folder / plan["output_name"]
    final_txt = folder / "cover_letter.txt"
    sent = sent_on(folder)
    if sent and (final_pdf.exists() or final_txt.exists()):
        sys.exit(f"nothing written. This application was sent on {sent}, and the "
                 f"letter in {folder} is the record of it.")

    # Advisory: a full formal name reads as machine-written, but which short
    # name is right is a judgement ("Deutsche Bank" is not "Deutsche").
    short = names_of(plan["company"])[0]
    if short != plan["company"]:
        print(f"note: the letter says '{plan['company']}'. If people just say "
              f"'{short}', use that as the plan's company.")

    work = rooted(args.work)
    work.mkdir(parents=True, exist_ok=True)

    listed = {name.lower() for name in plan["_do_not_name"]}
    plan["_other_companies"] = [
        name for name in others(companies_in_plans(work), plan["company"])
        if name.lower() not in listed]
    checked = plan["_do_not_name"] + plan["_other_companies"]
    if not checked:
        print("warning: no CV plans and no 'do not name' list - the check for "
              "another employer's name is not running.", file=sys.stderr)

    docx_path = work / f"{plan['folder']}-cover-letter.docx"
    build_docx(text, docx_path)
    readable = plain(text)

    # Rendered and checked in the work directory. Nothing is placed in the
    # application folder until it has passed, so a rejected run cannot delete
    # or overwrite a good letter an earlier run produced.
    try:
        staged_pdf = to_pdf(docx_path, work)
    except RenderError as exc:
        sys.exit(f"PDF step failed: {exc}")

    pages = page_count(staged_pdf)
    rendered = text_of(staged_pdf)

    problems = check(readable, rendered, pages, plan)
    if problems:
        staged_pdf.unlink(missing_ok=True)
        docx_path.unlink(missing_ok=True)
        sys.exit("letter rejected, nothing written:\n  - " + "\n  - ".join(problems))

    staged_pdf.replace(final_pdf)

    # The .txt exists because many portals want the letter pasted into a box,
    # not attached. Same words as the PDF, from the same assembly.
    final_txt.write_text(readable + "\n", encoding="utf8")

    print(f"{plan['company']} - {plan['role']}  [{plan['variant']}]")
    print(f"  {final_pdf}  ({pages} page{'s' if pages != 1 else ''})")
    print(f"  {final_txt}  (paste-ready)")
    print(f"\nNames {plan['company']} and no other company on the list of "
          f"{len(checked)}. Read it before sending.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
