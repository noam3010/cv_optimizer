"""Turn the tailored .docx into the PDF that actually gets sent."""

import re
import shutil
import subprocess
import tempfile
from pathlib import Path


def normalise(text):
    """Collapse whitespace, so a check survives the line breaks a PDF adds.

    A hyphenated word is rejoined first. When a line break lands on the hyphen
    in "e-commerce", the extracted text holds "e-" and "commerce" on separate
    lines, and collapsing whitespace alone turns that into "e- commerce" - so
    an edit that did land is reported missing from the PDF. The hyphen is kept
    rather than dropped: LibreOffice is not hyphenating these paragraphs, so a
    hyphen before a break is part of the word, not an artefact of wrapping.
    """
    text = re.sub(r"-[ \t]*\n[ \t]*", "-", text.replace("\u200b", ""))
    return re.sub(r"\s+", " ", text).strip()


class RenderError(Exception):
    pass


def _soffice():
    for name in ("soffice", "libreoffice"):
        found = shutil.which(name)
        if found:
            return found
    raise RenderError(
        "LibreOffice not found. Install it, or export the .docx to PDF by hand."
    )


def to_pdf(docx_path, out_dir):
    """Convert to PDF and return the path.

    LibreOffice is run against a throwaway profile. Without that, a conversion
    started while the user has LibreOffice open on screen either fails outright
    or quietly hands the job to the running instance.
    """
    docx_path, out_dir = Path(docx_path), Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="cvopt-soffice-") as profile:
        result = subprocess.run(
            [
                _soffice(),
                f"-env:UserInstallation=file://{profile}",
                "--headless",
                "--convert-to", "pdf",
                "--outdir", str(out_dir),
                str(docx_path),
            ],
            capture_output=True,
            text=True,
            timeout=180,
        )

    pdf_path = out_dir / (docx_path.stem + ".pdf")
    if not pdf_path.exists():
        raise RenderError(
            f"LibreOffice produced no PDF.\n{result.stdout.strip()}\n{result.stderr.strip()}"
        )
    return pdf_path


def page_count(pdf_path):
    if shutil.which("pdfinfo"):
        out = subprocess.run(
            ["pdfinfo", str(pdf_path)], capture_output=True, text=True, check=True
        ).stdout
        match = re.search(r"^Pages:\s+(\d+)", out, re.M)
        if match:
            return int(match.group(1))
    # poppler missing: count page objects in the raw file
    return max(1, Path(pdf_path).read_bytes().count(b"/Type /Page") -
                  Path(pdf_path).read_bytes().count(b"/Type /Pages"))


def text_of(pdf_path):
    """Extracted text, used to confirm an edit survived into the PDF."""
    if not shutil.which("pdftotext"):
        return None
    return subprocess.run(
        ["pdftotext", "-layout", str(pdf_path), "-"],
        capture_output=True, text=True, check=True,
    ).stdout


def _pages_of(pdf_path):
    """Extracted text, one entry per page. Empty list if pdftotext is missing."""
    if not shutil.which("pdftotext"):
        return []
    pages = []
    for number in range(1, page_count(pdf_path) + 1):
        pages.append(subprocess.run(
            ["pdftotext", "-layout", "-f", str(number), "-l", str(number),
             str(pdf_path), "-"],
            capture_output=True, text=True, check=True,
        ).stdout)
    return pages


def _indent(line):
    return len(line) - len(line.lstrip())


def _bullet_widows(text, limit=2):
    """Bullets whose wrap leaves `limit` words or fewer stranded on a line.

    A one-word second line is the defect this catches: the bullet is a few
    characters too long for the text column, so a word falls through on its
    own and the justified line above it stretches to fill the gap. It reads as
    a mistake even though the wording is fine.

    A continuation line is identified by indentation, not by guessing at
    headings: the text of a hanging-indent bullet starts further right than
    its own first line, while section headings and role lines sit at the left
    margin. That holds whatever the wording is.
    """
    found = []
    lines = text.splitlines()
    for index, line in enumerate(lines):
        if "●" not in line:
            continue
        tail = []
        for following in lines[index + 1:]:
            if not following.strip() or "●" in following \
                    or _indent(following) <= _indent(line):
                break
            tail.append(following.strip())
        words = " ".join(tail).split()
        if 0 < len(words) <= limit:
            opening = line.split("●", 1)[1].strip()
            found.append((" ".join(words), opening))
    return found


def _heading_like(line):
    """A short left-margin line that introduces what follows, e.g. "Education".

    Deliberately narrow. A role line carries a date range and a dash, and an
    education or course line carries a year, so requiring a bare line of at
    most three words with no digits and no end punctuation leaves those out.
    """
    stripped = line.strip()
    return (stripped and _indent(line) == 0 and len(stripped.split()) <= 3
            and not any(character.isdigit() for character in stripped)
            and stripped[-1] not in ".:,"
            and "●" not in stripped
            and "–" not in stripped and " - " not in stripped)


def _stranded_headings(pages, window=3):
    """Section headings sitting in the last few lines of a page.

    The section then starts at the bottom of one page and finishes on the
    next, which is worse than simply starting on the next page. `window` is
    the number of trailing lines treated as "the bottom": at 3 it catches a
    heading followed by a single entry, which is the shape that actually goes
    wrong, without complaining about a section that genuinely fills the page.
    """
    found = []
    for number, page in enumerate(pages[:-1], start=1):
        tail = [line for line in page.splitlines() if line.strip()][-window:]
        for line in tail:
            if _heading_like(line):
                found.append((line.strip(), number))
    return found


def layout_warnings(pdf_path):
    """Cosmetic defects in the rendered PDF, as a list of sentences.

    Advisory on purpose. These do not make a CV wrong to send the way a
    missing edit or an over-long PDF does, and a build must not fail on them -
    but they are invisible unless someone opens the PDF and looks, which is
    exactly why they survive. Printing them on every build is the point.
    """
    pdf_path = Path(pdf_path)
    text = text_of(pdf_path)
    if text is None:
        return []

    warnings = []
    for tail, opening in _bullet_widows(text):
        warnings.append(
            f'"{tail}" is alone on a line - the bullet starting "{opening[:45]}" '
            "is just too long for the column"
        )
    for heading, number in _stranded_headings(_pages_of(pdf_path)):
        warnings.append(
            f'the "{heading}" heading sits at the foot of page {number}, '
            f"so the section is split across pages {number} and {number + 1}"
        )
    return warnings
