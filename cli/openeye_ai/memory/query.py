"""Parse natural-language memory questions into structured filters.

``"when was the red mug last seen?"`` -> labels ``{"mug"}`` (matched against
labels actually stored), attribute terms ``["red"]``, intent ``last_seen``.
``"was a person here in the last 2 hours"`` -> time window of 2h.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from openeye_ai.memory.embeddings import STOPWORDS, tokenize

_UNITS = {
    "s": 1, "sec": 1, "secs": 1, "second": 1, "seconds": 1,
    "m": 60, "min": 60, "mins": 60, "minute": 60, "minutes": 60,
    "h": 3600, "hr": 3600, "hrs": 3600, "hour": 3600, "hours": 3600,
    "d": 86400, "day": 86400, "days": 86400,
    "w": 604800, "week": 604800, "weeks": 604800,
}  # fmt: skip

_WINDOW_RE = re.compile(
    r"\b(?:in\s+the\s+|within\s+the\s+|during\s+the\s+|over\s+the\s+)?"
    r"(?:last|past|previous)\s+(?:(\d+)\s*)?([a-z]+)\b"
)

_LAST_SEEN_RE = re.compile(
    r"\b(last\s+seen|last\s+time|most\s+recent(?:ly)?|latest|when\s+(?:was|were|did))\b"
)
_FIRST_SEEN_RE = re.compile(r"\b(first\s+seen|first\s+time|earliest)\b")


@dataclass
class ParsedQuestion:
    text: str
    terms: list[str] = field(default_factory=list)  # content words
    labels: list[str] = field(default_factory=list)  # matched known labels
    attributes: list[str] = field(default_factory=list)  # terms that aren't labels
    since: datetime | None = None
    until: datetime | None = None
    intent: str = "search"  # search | last_seen | first_seen


def _singular(word: str) -> str:
    if len(word) > 3 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 3 and word.endswith("es") and word[-3] in "sxz":
        return word[:-2]
    if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


def _parse_window(text: str, now: datetime) -> tuple[datetime | None, datetime | None]:
    t = text.lower()
    if re.search(r"\btoday\b", t):
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        return start, None
    if re.search(r"\byesterday\b", t):
        end = now.replace(hour=0, minute=0, second=0, microsecond=0)
        return end - timedelta(days=1), end
    if re.search(r"\bthis\s+week\b", t):
        return now - timedelta(days=7), None
    m = _WINDOW_RE.search(t)
    if m:
        n = int(m.group(1)) if m.group(1) else 1
        unit = _UNITS.get(m.group(2))
        if unit:
            return now - timedelta(seconds=n * unit), None
    return None, None


def parse_question(
    text: str,
    known_labels: list[str] | None = None,
    now: datetime | None = None,
) -> ParsedQuestion:
    now = now or datetime.now(timezone.utc)
    lowered = text.lower()
    since, until = _parse_window(lowered, now)

    intent = "search"
    if _FIRST_SEEN_RE.search(lowered):
        intent = "first_seen"
    elif _LAST_SEEN_RE.search(lowered):
        intent = "last_seen"

    # Strip the time phrase so "last 2 hours" doesn't become a search term.
    stripped = _WINDOW_RE.sub(" ", lowered)
    stripped = re.sub(r"\b(today|yesterday|this\s+week)\b", " ", stripped)
    tokens = tokenize(stripped)
    terms = [t for t in tokens if t not in STOPWORDS and t not in _UNITS]

    labels: list[str] = []
    used: set[int] = set()
    for label in sorted(known_labels or [], key=len, reverse=True):
        ltoks = [_singular(t) for t in tokenize(label)]
        if not ltoks:
            continue
        norm = [_singular(t) for t in tokens]
        for i in range(len(norm) - len(ltoks) + 1):
            if norm[i : i + len(ltoks)] == ltoks and not used & set(
                range(i, i + len(ltoks))
            ):
                labels.append(label)
                used.update(range(i, i + len(ltoks)))
                break
    label_words = {_singular(t) for lb in labels for t in tokenize(lb)}
    attributes = [t for t in terms if _singular(t) not in label_words]

    return ParsedQuestion(
        text=text,
        terms=terms,
        labels=labels,
        attributes=attributes,
        since=since,
        until=until,
        intent=intent,
    )
