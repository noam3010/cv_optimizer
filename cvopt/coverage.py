"""Does the PDF that gets sent actually speak to what the posting asked for?

optimize.py already checks that every planned edit landed. That is a
different question. A plan can apply perfectly and the CV still never
mention stakeholder management.

This pass asks the second question mechanically, and only reports. A term
the posting uses and the CV does not can mean three different things - a
real gap in the CV, the same thing worded differently on each side, or
something Noam has genuinely never done - and counting words cannot tell
those apart. The point is to put a reader in front of the handful of
requirements worth arguing about, not to score the CV.
"""

import re

# Words a posting uses to sound demanding. They carry no requirement, and
# leaving them in would bury the terms that do.
FLUFF = {
    "a", "ability", "able", "about", "accurately", "across", "advanced",
    "advantage", "advantageous", "against", "all", "an", "and", "any", "are",
    "as", "assess", "at", "be", "both", "but", "by", "can", "clear",
    "comfortable", "core", "demonstrated", "deep", "detail", "effectively",
    "excellent", "experience",
    "experienced", "first", "for", "from", "good", "great", "growing", "hands",
    "have",
    "high", "highly", "in", "including", "into", "is", "it", "its", "knowledge",
    "capabilities", "capability", "fluent", "large", "like", "many", "minimum",
    "multiple", "must", "of", "on", "or", "other", "others",
    "plus", "preferred", "proficiency", "proficient", "proven", "related",
    "relevant", "similar", "skill", "solid", "strong", "that", "the", "their",
    "them", "they", "this", "to", "tools", "understanding", "use", "using",
    "very", "well", "with", "within", "work", "working", "years", "you", "your",
}

# Suffixes stripped from both sides, longest first, so that "reporting" and
# "reports" meet at "report". Deliberately crude: a stem only has to be
# consistent, not correct.
SUFFIXES = ("ations", "ation", "ions", "ing", "ies", "ion", "ity", "ally",
            "ed", "al", "es", "ly", "s")

MIN_STEM = 4


# Doubled-consonant and -our spellings cannot be handled by a rule: -lling
# would rewrite selling and falling, and -our would rewrite four and your. The
# ones that actually turn up in analytics postings are listed instead. labelling
# and modelling matter most - a posting can spell either way and this tool is
# read by postings about labeling and models.
SPELLINGS = {
    "labelling": "labeling", "labelled": "labeled",
    "modelling": "modeling", "modelled": "modeled",
    "behaviour": "behavior", "behavioural": "behavioral",
    "catalogue": "catalog", "programme": "program",
    "centre": "center", "licence": "license",
    "colour": "color", "favour": "favor", "rigour": "rigor",
}


def _british_to_american(text):
    """British and American spellings are the same requirement.

    -yse matters as much as -ise: a posting asking for "analysing data"
    against a CV saying "analyzing" reported the word missing, because the
    two stem to analys and analyz and never meet.
    """
    for british, american in SPELLINGS.items():
        text = re.sub(rf"\b{british}\b", american, text)
    text = re.sub(r"isation\b", "ization", text)
    text = re.sub(r"ise\b", "ize", text)
    text = re.sub(r"ising\b", "izing", text)
    text = re.sub(r"yse\b", "yze", text)
    text = re.sub(r"ysing\b", "yzing", text)
    return re.sub(r"ysed\b", "yzed", text)


def _stem(word):
    for suffix in SUFFIXES:
        if word.endswith(suffix) and len(word) - len(suffix) >= MIN_STEM:
            return word[: -len(suffix)]
    return word


WORD = r"[a-z0-9][a-z0-9+#]*(?:-[a-z0-9][a-z0-9+#]*)*"


def _words(text):
    """Words, with a hyphenated compound kept whole - "sell-out" is one term,
    and splitting it produced a missing "out" that meant nothing."""
    return [w for w in re.findall(WORD, _british_to_american(text.lower()))
            if not w.replace("+", "").replace("-", "").isdigit()]


def _match_keys(word):
    """How one word may be written on the other side: as-is, and unhyphenated,
    so a CV saying "ecommerce" answers a posting saying "e-commerce"."""
    keys = {_stem(word)}
    if "-" in word:
        keys.add(_stem(word.replace("-", "")))
    return keys


def _tokens(text):
    """Every form the PDF offers, including each part of a compound, so that a
    posting writing "sell out" still meets a CV writing "sell-out"."""
    found = set()
    for word in _words(text):
        found |= _match_keys(word)
        found.update(_stem(part) for part in word.split("-") if len(part) > 2)
    return found


def terms(requirement):
    """The content terms of one requirement, in order, without repeats."""
    seen, out = set(), []
    for word in _words(requirement):
        stem = _stem(word)
        if word in FLUFF or stem in FLUFF or stem in seen:
            continue
        seen.add(stem)
        out.append({"term": word, "keys": _match_keys(word)})
    return out


def _flatten(text):
    """PDF text as one line, with words that a line break hyphenated rejoined."""
    text = re.sub(r"(\w)-\s*\n\s*(\w)", r"\1\2", text)
    return re.sub(r"\s+", " ", text).strip().lower()


def check(requirement, flat, stems):
    """One requirement against the PDF: the whole phrase, then its terms."""
    whole = _british_to_american(re.sub(r"\s+", " ", requirement).strip().lower())
    rows = terms(requirement)
    found = [t for t in rows if t["keys"] & stems]
    missing = [t for t in rows if not (t["keys"] & stems)]
    return {
        "requirement": requirement,
        "exact": bool(whole) and whole in flat,
        "present": [t["term"] for t in found],
        "missing": [t["term"] for t in missing],
    }


def verdict(row):
    """covered, partial or absent - how far to read before thinking."""
    if row["exact"] or (row["present"] and not row["missing"]):
        return "covered"
    return "partial" if row["present"] else "absent"


BUCKETS = ("must_have", "nice_to_have", "emphasis")


def report(job, rendered, pdf_name):
    """The coverage of one PDF, as data for a reader or a later screen."""
    out = {
        "company": job.get("company", ""),
        "role": job.get("role", ""),
        "pdf": pdf_name,
        # Carried so that anything reading this file reads the gaps from the
        # same place. A term missing because Noam has never done it is not a
        # finding, and must never become a suggestion to claim it.
        "known_gaps": list(job.get("gaps", [])),
    }
    if rendered is None:
        out["checked"] = False
        out["note"] = ("no text could be extracted from the PDF - pdftotext is "
                       "missing, or the PDF holds no text layer. Nothing was "
                       "checked; this is not a report of missing keywords.")
        return out

    flat = _flatten(rendered)
    stems = _tokens(rendered)
    out["checked"] = True
    out["extracted_words"] = len(stems)
    for bucket in BUCKETS:
        rows = []
        for requirement in job.get(bucket, []):
            row = check(requirement, flat, stems)
            row["verdict"] = verdict(row)
            rows.append(row)
        out[bucket] = rows
    out["missing_terms"] = missing_terms(out)
    return out


def missing_terms(report_data):
    """The words the posting leans on that the PDF never says, most-repeated
    first. This is the part worth reading: a per-requirement verdict is only
    as meaningful as the requirement is short, while a term the posting uses
    four times and the CV never uses is the same finding either way.

    Each is marked if it is already named in the plan's own gaps, because a
    term missing for that reason is answered, not outstanding.
    """
    gap_stems = set()
    for gap in report_data.get("known_gaps", []):
        gap_stems |= _tokens(gap)

    counts, where = {}, {}
    for bucket in BUCKETS:
        for row in report_data.get(bucket, []):
            for term in row["missing"]:
                counts[term] = counts.get(term, 0) + 1
                where.setdefault(term, set()).add(bucket)
    return [
        {
            "term": term,
            "asked": counts[term],
            "buckets": sorted(where[term]),
            "in_known_gaps": bool(_match_keys(term) & gap_stems),
        }
        for term in sorted(counts, key=lambda t: (-counts[t], t))
    ]


SHOW = 6


def summary(report_data):
    """One line for the console, or None when there was nothing to check.

    It names missing words rather than counting satisfied requirements. A
    tally of requirements reads 0 of 8 for any posting written in sentences,
    because one leftover word sinks a whole line - which looks like an alarm
    and carries no information.
    """
    if not report_data.get("checked"):
        return None
    if not any(report_data.get(bucket) for bucket in BUCKETS):
        return "the plan lists no requirements, so nothing to compare"

    open_terms = [t for t in report_data["missing_terms"] if not t["in_known_gaps"]]
    known = len(report_data["missing_terms"]) - len(open_terms)
    if not open_terms:
        return ("every term the posting uses is in the PDF"
                + (f", bar {known} already in gaps" if known else ""))
    shown = ", ".join(t["term"] for t in open_terms[:SHOW])
    more = len(open_terms) - SHOW
    return ("not in the PDF: " + shown
            + (f" +{more} more" if more > 0 else "")
            + (f"; {known} known gaps left out" if known else ""))
