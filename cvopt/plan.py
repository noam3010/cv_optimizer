"""The edit plan: what Claude decided, in a form the tool can apply and check.

Claude reads the posting and decides the wording. This file is that decision
written down. Everything after it is mechanical, so the CV that gets sent and
the change log that explains it are always produced from the same source and
cannot drift apart.
"""

import json
from datetime import date, timedelta
from pathlib import Path

OUTCOMES = ("pending", "no_reply", "rejected", "screening", "interview", "offer", "withdrawn")

REQUIRED_JOB_FIELDS = ("company", "role", "url")
JOB_FIELDS = (
    "id", "company", "company_domains", "role", "seniority", "location",
    "industry", "source", "url", "must_have", "nice_to_have", "emphasis",
    "gaps", "applied", "reference", "outcome", "outcome_date", "last_contact",
    "follow_up_due", "summary", "fit_note",
)
LIST_FIELDS = ("company_domains", "must_have", "nice_to_have", "emphasis", "gaps")

FOLLOW_UP_DAYS = 14


class PlanError(Exception):
    pass


def slug(text):
    keep = [c.lower() if c.isalnum() else "-" for c in str(text)]
    return "-".join(filter(None, "".join(keep).split("-")))


def load(path):
    try:
        raw = json.loads(Path(path).read_text(encoding="utf8"))
    except json.JSONDecodeError as exc:
        raise PlanError(f"{path} is not valid JSON: {exc}") from exc

    job = raw.get("job")
    if not isinstance(job, dict):
        raise PlanError("plan needs a 'job' object")
    for field in REQUIRED_JOB_FIELDS:
        if not job.get(field):
            raise PlanError(f"job.{field} is required")

    job.setdefault("applied", date.today().isoformat())
    job.setdefault("outcome", "pending")
    if job["outcome"] not in OUTCOMES:
        raise PlanError(f"job.outcome must be one of {', '.join(OUTCOMES)}")
    for field in LIST_FIELDS:
        value = job.setdefault(field, [])
        if not isinstance(value, list):
            raise PlanError(f"job.{field} must be a list")
    for field in ("reference", "outcome_date", "last_contact", "summary", "fit_note"):
        job.setdefault(field, "")

    job.setdefault("id", f"{job['applied']}-{slug(job['company'])}-{slug(job['role'])}")
    if not job.get("follow_up_due"):
        applied = date.fromisoformat(job["applied"])
        job["follow_up_due"] = (applied + timedelta(days=FOLLOW_UP_DAYS)).isoformat()

    edits = raw.setdefault("edits", [])
    for n, edit in enumerate(edits, 1):
        for field in ("where", "old", "new", "why"):
            if not edit.get(field):
                raise PlanError(f"edit {n} is missing '{field}'")
        if edit["old"] == edit["new"]:
            raise PlanError(f"edit {n} changes nothing")

    for n, move in enumerate(raw.setdefault("moves", []), 1):
        for field in ("move", "before", "why"):
            if not move.get(field):
                raise PlanError(f"move {n} is missing '{field}'")

    if not edits and not raw["moves"]:
        raise PlanError("the plan makes no changes at all")

    raw.setdefault("not_changed", [])
    raw.setdefault("max_pages", 2)
    raw.setdefault("output_name", "CV.pdf")
    raw.setdefault("folder", f"{slug(job['company'])}-{slug(job['role'])}-{job['applied']}")
    return raw
