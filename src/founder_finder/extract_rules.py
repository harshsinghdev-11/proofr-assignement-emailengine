from __future__ import annotations

import re
from dataclasses import dataclass, field

# Evidence: lines that mention founding (not used alone for names)
FOUNDER_LINE_RE = re.compile(
    r"\b("
    r"co-?founders?|founded by|was founded by|established by|founding team"
    r")\b",
    re.I,
)

FOUNDED_BY_RE = re.compile(
    r"\b(?:was\s+)?founded\s+by\s+"
    r"([A-Z][\w'.-]+(?:\s+(?:[A-Z][\w'.-]+|van|de|von|da|del|la|le|bin|al|O'[A-Z][a-z]+)){0,4})"
    r"(?:\s+(?:and|,)\s+"
    r"([A-Z][\w'.-]+(?:\s+(?:[A-Z][\w'.-]+|van|de|von|da|del|la|le|bin|al|O'[A-Z][a-z]+)){0,4}))*",
    re.I,
)

# Jane Doe, Co-Founder  |  Co-Founders: Jane Doe and John Smith
NAME_COMMA_FOUNDER_RE = re.compile(
    r"\b([A-Z][\w'.-]+(?:\s+[A-Z][\w'.-]+){1,4})\s*,\s*(?:Co-?)?Founders?\b",
    re.I,
)

FOUNDERS_LABEL_RE = re.compile(
    r"\b(?:Co-?)?Founders?\s*:\s*"
    r"([A-Z][\w'.-]+(?:\s+[A-Z][\w'.-]+){0,4}(?:\s*(?:,|and|&)\s*[A-Z][\w'.-]+(?:\s+[A-Z][\w'.-]+){0,4})*)",
    re.I,
)

# Skip "Founder and CEO, Acme Corp" — company name after comma, not a person
FOUNDER_AND_CEO_COMPANY_RE = re.compile(r"\bFounder\s+and\s+CEO\s*,\s*", re.I)

NAME_TOKEN_RE = re.compile(
    r"^[A-Z][\w'.-]+(?:\s+(?:[A-Z][\w'.-]+|van|de|von|da|del|la|le|bin|al|O'[A-Z][a-z]+)){1,4}$"
)

PERSON_NAME_RE = re.compile(
    r"^[A-Z][\w'.-]+\s+[A-Z][\w'.-]+(?:\s+[A-Z][\w'.-]+)?$"
)

ORG_SUFFIX_RE = re.compile(
    r"\b(Ventures?|Capital|Partners?|Holdings?|Group|Labs?|Media|Global|"
    r"Industries|Corporation|Corp\.?|Inc\.?|LLC|Ltd\.?|Company|Co\.?|"
    r"Technologies|Tech|Software|Systems|Solutions|Services|Bank|Fund|"
    r"Enterprises?|International|Worldwide|Network|Platform|Studios?)\s*$",
    re.I,
)

ROLE_NOISE = frozenset(
    {
        "founder",
        "co-founder",
        "cofounder",
        "ceo",
        "cto",
        "our",
        "the",
        "company",
        "team",
        "about",
        "story",
        "established",
        "enterprises",
    }
)


@dataclass
class RuleExtraction:
    founders: list[str] = field(default_factory=list)
    evidence: list[str] = field(default_factory=list)
    confidence: str = "low"  # low | medium | high


def _looks_like_org(name: str) -> bool:
    name = name.strip()
    if ORG_SUFFIX_RE.search(name):
        return True
    tokens = name.split()
    if len(tokens) == 1:
        return True
    if tokens[0].lower() in ROLE_NOISE or tokens[-1].lower() in ROLE_NOISE:
        return True
    return False


def _is_person_name(name: str) -> bool:
    candidate = name.strip().strip(".")
    if not candidate or candidate.lower() in ROLE_NOISE:
        return False
    if _looks_like_org(candidate):
        return False
    if not NAME_TOKEN_RE.match(candidate):
        return False
    return bool(PERSON_NAME_RE.match(candidate))


def _split_name_list(blob: str) -> list[str]:
    parts = re.split(r",|\band\b|&", blob, flags=re.I)
    names: list[str] = []
    for part in parts:
        candidate = part.strip().strip(".")
        if _is_person_name(candidate):
            names.append(candidate)
    return names


def _dedupe(names: list[str]) -> list[str]:
    seen: set[str] = set()
    unique: list[str] = []
    for n in names:
        key = n.lower()
        if key in seen:
            continue
        seen.add(key)
        unique.append(n)
    return unique


def extract_from_text(text: str, max_evidence: int = 8) -> RuleExtraction:
    result = RuleExtraction()
    if not text:
        return result

    names: list[str] = []
    evidence: list[str] = []

    for match in FOUNDED_BY_RE.finditer(text):
        blob = match.group(0)
        names.extend(_split_name_list(match.group(1) or ""))
        for i in range(2, match.lastindex + 1 if match.lastindex else 1):
            g = match.group(i)
            if g:
                names.extend(_split_name_list(g))
        evidence.append(blob.strip()[:400])

    for match in NAME_COMMA_FOUNDER_RE.finditer(text):
        name = match.group(1).strip()
        if _is_person_name(name):
            names.append(name)
            evidence.append(match.group(0).strip()[:400])

    for match in FOUNDERS_LABEL_RE.finditer(text):
        names.extend(_split_name_list(match.group(1)))
        evidence.append(match.group(0).strip()[:400])

    for line in text.splitlines():
        line = line.strip()
        if not line or len(line) < 12:
            continue
        if FOUNDER_AND_CEO_COMPANY_RE.search(line):
            continue
        if not FOUNDER_LINE_RE.search(line):
            continue
        if line not in evidence:
            evidence.append(line[:400])
        for match in NAME_COMMA_FOUNDER_RE.finditer(line):
            name = match.group(1).strip()
            if _is_person_name(name):
                names.append(name)
        for match in FOUNDERS_LABEL_RE.finditer(line):
            names.extend(_split_name_list(match.group(1)))
        for match in FOUNDED_BY_RE.finditer(line):
            names.extend(_split_name_list(match.group(1) or ""))

    unique_names = _dedupe(names)
    result.founders = unique_names
    result.evidence = evidence[:max_evidence]

    if len(unique_names) >= 2:
        result.confidence = "high"
    elif len(unique_names) == 1 and evidence:
        result.confidence = "medium"
    else:
        result.confidence = "low"

    return result