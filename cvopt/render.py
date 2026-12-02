"""Turn the tailored .docx into the PDF that actually gets sent."""

import re
import shutil
import subprocess
import tempfile
from pathlib import Path


def normalise(text):
    """Collapse whitespace, so a check survives the line breaks a PDF adds."""
    return re.sub(r"\s+", " ", text.replace("\u200b", "")).strip()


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
