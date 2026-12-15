"""The edit plan: what Claude decided, in a form the tool can apply and check.

Claude reads the posting and decides the wording. This file is that decision
written down. Everything after it is mechanical, so the CV that gets sent and
the change log that explains it are always produced from the same source and
cannot drift apart.
"""

import json
from datetime import date, timedelta
from pathlib import Path

# not_sent is a real state and not a failure: a CV and a change log are worth
# keeping for an application that was prepared and then decided against, and
# the folder is the record of that decision. It was being written into job.md
# by hand because the loader rejected it, which is how a false applied date
# got into one of those folders.
NOT_SENT = "not_sent"
# A folder that claims a send nothing corroborates: no receipt, no reply, and
# nobody who remembers pressing the button. It is not pending, because there
# may be nothing to wait for, and it is not not_sent, because a real send would
# be erased by saying so. The honest record is that we do not know, and the
# date in `applied` is a claim rather than a fact.
UNCONFIRMED = "unconfirmed"
OUTCOMES = ("pending", "no_reply", "rejected", "screening", "interview",
            "offer", "withdrawn", NOT_SENT, UNCONFIRMED)
# Outcomes that end the thread. no_reply is not one of them: silence is a
# reason to chase, not an answer. Nor is unconfirmed: it needs resolving.
CLOSED = ("rejected", "withdrawn", NOT_SENT)

REQUIRED_JOB_FIELDS = ("company", "role", "url")
JOB_FIELDS = (
    "id", "company", "company_domains", "role", "seniority", "location",
    "industry", "source", "portal", "submitted_via", "url", "must_have",
    "nice_to_have", "emphasis",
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

    job.setdefault("outcome", "pending")
    if job["outcome"] not in OUTCOMES:
        raise PlanError(f"job.outcome must be one of {', '.join(OUTCOMES)}")

    # `applied` is the date the application was sent, so it stays empty until
    # it is sent and is never filled in on the way there. Everything that only
    # needs a date to name a thing uses `prepared` instead.
    #
    # It used to default to today whenever the outcome was anything but
    # not_sent, which contradicted the line above and stamped a send date onto
    # every CV the moment it was built. A folder then claimed a send date for
    # an application that had never been sent and had no confirmation email
    # behind it. A date nobody can produce a receipt for is worse than no date,
    # so there is no default: the date arrives when the sending does, through
    # the plan and a --record-only rerun.
    job.setdefault("applied", "")

    applied_date = None
    if job["applied"]:
        # setdefault leaves an empty string in place, and an empty date reached
        # date.fromisoformat as a traceback rather than as a rejected plan.
        try:
            applied_date = date.fromisoformat(job["applied"])
        except (TypeError, ValueError) as exc:
            raise PlanError(f"job.applied must be a date like 2026-12-02, "
                            f"not {job['applied']!r}") from exc
    prepared = job["applied"] or date.today().isoformat()
    for field in LIST_FIELDS:
        value = job.setdefault(field, [])
        if not isinstance(value, list):
            raise PlanError(f"job.{field} must be a list")
    for field in ("reference", "outcome_date", "last_contact", "summary", "fit_note"):
        job.setdefault(field, "")

    if job["outcome"] == NOT_SENT and not job["outcome_date"]:
        job["outcome_date"] = prepared

    job.setdefault("id", f"{prepared}-{slug(job['company'])}-{slug(job['role'])}")
    # Nothing was sent, so there is nobody to follow up with. Nothing is open
    # either once the answer has arrived: a closed application kept its
    # follow-up date, so recording a rejection left a chase in the record for a
    # thread that had already ended.
    if job["outcome"] in CLOSED:
        job["follow_up_due"] = ""
    elif not job.get("follow_up_due"):
        job["follow_up_due"] = (
            (applied_date + timedelta(days=FOLLOW_UP_DAYS)).isoformat()
            if applied_date else ""
        )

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
    raw.setdefault("folder", f"{slug(job['company'])}-{slug(job['role'])}-{prepared}")
    return raw
