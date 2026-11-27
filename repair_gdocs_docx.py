#!/usr/bin/env python3
"""Repair the layout damage Google Docs does when exporting this CV to .docx.

Google Docs' .docx export writes three things that Word and LibreOffice render
differently from how Docs itself renders them:

  1. The profile photo is anchored with square text wrapping, which pushes the
     name and contact block down below the photo instead of beside it.
  2. Right tab stops are written at 10800 twips (7.5"), which is outside the
     text area for this page's margins, so the right-hand dates on the
     Education and Courses lines fall off the page and vanish.
  3. Paragraph measurements are written as fractions (e.g. w:right="-29.52755"),
     which is invalid in OOXML - the attribute must be a whole number of twips.

Usage:  python3 repair_gdocs_docx.py <downloaded.docx> <repaired.docx>
"""
import re
import sys
import zipfile


def repair(src, dst):
    with zipfile.ZipFile(src) as z:
        names = z.namelist()
        data = {n: z.read(n) for n in names}

    doc = data["word/document.xml"].decode("utf8")
    changes = []

    # text area width in twips, from the section's page size and margins
    page = re.search(r'<w:pgSz[^>]*w:w="(\d+)"', doc)
    marg = re.search(r'<w:pgMar[^>]*>', doc)
    left = re.search(r'w:left="(\d+)"', marg.group(0)) if marg else None
    right = re.search(r'w:right="(\d+)"', marg.group(0)) if marg else None
    if page and left and right:
        text_width = int(page.group(1)) - int(left.group(1)) - int(right.group(1))
    else:
        text_width = 9746  # letter with this CV's 1247-twip margins

    # 1. photo: square wrap -> no wrap, so the header text keeps the full width
    n = len(re.findall(r"<wp:wrapSquare[^>]*/>", doc))
    doc = re.sub(r"<wp:wrapSquare[^>]*/>", "<wp:wrapNone/>", doc)
    changes.append(f"photo wrap square -> none: {n}")

    # 2. pull any tab stop back inside the text area
    moved = 0
    def clamp_tab(m):
        nonlocal moved
        pos = int(m.group(2))
        if pos <= text_width:
            return m.group(0)
        moved += 1
        return f'{m.group(1)}w:pos="{text_width}"'
    doc = re.sub(r'(<w:tab\b[^>]*?)w:pos="(\d+)"', clamp_tab, doc)
    changes.append(f"tab stops clamped to {text_width} twips: {moved}")

    # 3. round fractional measurements to whole twips
    attrs = "right|left|firstLine|hanging|before|after|line|start|end"
    frac = re.findall(rf'w:(?:{attrs})="-?\d+\.\d+"', doc)
    doc = re.sub(
        rf'(w:(?:{attrs}))="(-?\d+\.\d+)"',
        lambda m: f'{m.group(1)}="{round(float(m.group(2)))}"',
        doc,
    )
    changes.append(f"fractional measurements rounded: {len(frac)}")

    data["word/document.xml"] = doc.encode("utf8")

    with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as z:
        for name in names:
            z.writestr(name, data[name])

    return changes


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    for line in repair(sys.argv[1], sys.argv[2]):
        print(line)
    print(f"wrote {sys.argv[2]}")
