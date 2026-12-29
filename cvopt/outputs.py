"""The two files a run generates from the plan: changes.txt and job.md."""

import textwrap
from pathlib import Path

from .plan import JOB_FIELDS, LIST_FIELDS

# The prose lives in the body, not the header. The header is for fields
# that can be searched across every application.
HEADER_FIELDS = tuple(f for f in JOB_FIELDS if f not in ("summary", "fit_note"))

WRAP = 68


def _block(prefix, text, indent="  "):
    """Wrap one quoted line of CV text so changes.txt stays readable."""
    body = textwrap.wrap(text, WRAP - len(indent) - 2) or [""]
    lines = [f'{indent}{prefix} "{body[0]}']
    for extra in body[1:]:
        lines.append(f"{indent}   {extra}")
    lines[-1] += '"'
    return lines


def changes_txt(plan, pages):
    job = plan["job"]
    out = [f"{job['company']} - {job['role']}", job["url"], job["applied"], ""]

    if job["emphasis"]:
        out += ["KEYWORDS DRIVING THESE EDITS",
                "  " + " · ".join(job["emphasis"]), ""]

    for edit in plan["edits"]:
        out.append(edit["where"].upper())
        out += _block("-", edit["old"])
        out += _block("+", edit["new"])
        out += textwrap.wrap(f"why: {edit['why']}", WRAP,
                             initial_indent="    ", subsequent_indent="         ")
        out.append("")

    for move in plan["moves"]:
        out.append(f"{move.get('where', 'ORDER').upper()} (moved)")
        out += textwrap.wrap(f"moved \"{move['move']}\" above \"{move['before']}\"",
                             WRAP, initial_indent="    ", subsequent_indent="    ")
        out += textwrap.wrap(f"why: {move['why']}", WRAP,
                             initial_indent="    ", subsequent_indent="         ")
        out.append("")

    if plan["not_changed"]:
        out.append("NOT CHANGED")
        for item in plan["not_changed"]:
            if isinstance(item, dict):
                label = item.get("item", "").strip()
                note = f"{label}: {item['note']}" if label else item["note"]
            else:
                note = str(item)
            out += textwrap.wrap(note, WRAP, initial_indent="    ",
                                 subsequent_indent="      ")
        out.append("")

    # Here and not in job.md: the cv-screen agent reads job.md, and it must not
    # see the author's reasoning. changes.txt is the file it is told not to open.
    if job["fit_note"]:
        out.append("MY READ")
        out += textwrap.wrap(job["fit_note"], WRAP, initial_indent="    ",
                             subsequent_indent="    ")
        out.append("")

    count = len(plan["edits"]) + len(plan["moves"])
    out.append(f"{count} edit{'s' if count != 1 else ''} · {pages} pages "
               f"· no new claims")
    return "\n".join(out) + "\n"


def _yaml_value(value):
    if isinstance(value, list):
        return "[" + ", ".join(str(v) for v in value) + "]"
    text = "" if value is None else str(value)
    if text == "" or any(c in text for c in ":#\"'\n"):
        return '"' + text.replace('"', '\\"') + '"'
    return text


def job_md(job):
    """Structured header for querying, short prose underneath for reading."""
    header = [f"{field}: {_yaml_value(job.get(field, [] if field in LIST_FIELDS else ''))}"
              for field in HEADER_FIELDS]
    body = [f"# {job['company']} - {job['role']}", ""]
    if job["summary"]:
        body += textwrap.wrap(job["summary"], WRAP) + [""]
    return "---\n" + "\n".join(header) + "\n---\n\n" + "\n".join(body)


def write(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf8")
    return path
