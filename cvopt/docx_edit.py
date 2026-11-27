"""Text edits on a .docx that keep the original formatting.

Two things make this harder than a find-and-replace:

  * Word splits a sentence across several runs for no visible reason, so the
    text you are looking for rarely sits in one run. A match is located in the
    paragraph's full text, then written back into the runs it actually spans.
  * Not every paragraph is a body paragraph. In this CV the name, tagline and
    contact block live inside a table, so anything that only walks
    ``document.paragraphs`` silently cannot see them.
"""

from docx.oxml.ns import qn
from docx.text.paragraph import Paragraph
from docx.text.run import Run


class EditError(Exception):
    """An edit could not be applied, and the caller must not pretend otherwise."""


def iter_paragraphs(document):
    """Yield every paragraph in document order, including inside nested tables."""
    for element in document.element.body.iter(qn("w:p")):
        yield Paragraph(element, document)


def paragraph_runs(paragraph):
    """Every run in a paragraph, including runs nested inside hyperlinks.

    ``Paragraph.runs`` skips hyperlink runs, which would make the email address
    in the contact line invisible to an edit.
    """
    return [Run(r, paragraph) for r in paragraph._p.iter(qn("w:r"))]


def find_paragraphs(document, text):
    """Paragraphs whose visible text contains ``text``."""
    return [p for p in iter_paragraphs(document) if text in p.text]


def find_one(document, text, what="text"):
    """The single paragraph containing ``text``, or an error explaining why not."""
    matches = find_paragraphs(document, text)
    if not matches:
        raise EditError(f"{what} not found in the CV: {text!r}")
    if len(matches) > 1:
        raise EditError(
            f"{what} is ambiguous - {len(matches)} paragraphs contain {text!r}. "
            "Use a longer, unique excerpt."
        )
    return matches[0]


def replace_text(paragraph, old, new):
    """Replace ``old`` with ``new``, keeping the formatting of where it started.

    The replacement inherits the formatting of the run the match begins in, and
    any other runs the match spans keep their own formatting for the text that
    survives. That is what preserves a bold label at the front of a bullet.
    """
    runs = paragraph_runs(paragraph)

    # Offsets must be taken before anything is mutated, or later runs shift.
    spans, cursor = [], 0
    for run in runs:
        spans.append((run, cursor, cursor + len(run.text)))
        cursor += len(run.text)

    full_text = "".join(run.text for run in runs)
    start = full_text.find(old)
    if start == -1:
        raise EditError(f"text to replace not found in its paragraph: {old!r}")
    if full_text.find(old, start + 1) != -1:
        raise EditError(
            f"text to replace appears more than once in one paragraph: {old!r}"
        )
    end = start + len(old)

    first = True
    for run, run_start, run_end in spans:
        if run_end <= start or run_start >= end:
            continue  # untouched by this match
        cut_from = max(start, run_start) - run_start
        cut_to = min(end, run_end) - run_start
        if first:
            run.text = run.text[:cut_from] + new + run.text[cut_to:]
            first = False
        else:
            run.text = run.text[:cut_from] + run.text[cut_to:]
    return True


def move_before(paragraph, target):
    """Move ``paragraph`` so it sits immediately before ``target``."""
    if paragraph._p is target._p:
        raise EditError("cannot move a paragraph before itself")
    target._p.addprevious(paragraph._p)


def document_text(document):
    """All visible text, one paragraph per line - used to verify an edit landed."""
    return "\n".join(p.text for p in iter_paragraphs(document))
