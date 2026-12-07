from __future__ import annotations

import re
from dataclasses import dataclass, field

from founder_finder.emails import PublishedEmail


@dataclass
class EmailPattern:
    pattern: str | None = None
    confidence: str = "low"
    sample_emails: list[str] = field(default_factory=list)


@dataclass
class InferredCandidate:
    email: str
    rank: int
    verified: bool = False
    note: str = "inferred from pattern — not published"


def _first_last(name: str) -> tuple[str, str]:
    parts = re.findall(r"[A-Za-z]+", name)
    if not parts:
        return "", ""
    first = parts[0].lower()
    last = parts[-1].lower() if len(parts) > 1 else ""
    return first, last


def classify_local_part(local: str, first: str, last: str) -> str | None:
    local = local.split("+", 1)[0].lower()
    if not first:
        return None
    variants = {
        "first": first,
        "first.last": f"{first}.{last}" if last else None,
        "firstlast": f"{first}{last}" if last else None,
        "flast": f"{first[0]}{last}" if last and first else None,
        "firstl": f"{first}{last[0]}" if last else None,
        "last": last if last else None,
        "first_last": f"{first}_{last}" if last else None,
    }
    for pattern, candidate in variants.items():
        if candidate and local == candidate:
            return pattern
    return None


def infer_pattern(samples: list[str], founder_name: str | None = None) -> EmailPattern:
    result = EmailPattern()
    if not samples:
        return result

    result.sample_emails = samples[:5]
    first, last = _first_last(founder_name or "")
    counts: dict[str, int] = {}
    for email in samples:
        local = email.split("@", 1)[0]
        pat = classify_local_part(local, first, last) if first else None
        if not pat and first:
            continue
        if not pat:
            if "." in local:
                pat = "first.last"
            elif "_" in local:
                pat = "first_last"
            else:
                pat = "firstlast"
        counts[pat] = counts.get(pat, 0) + 1

    if not counts:
        return result

    best = max(counts, key=lambda k: counts[k])
    result.pattern = best
    result.confidence = "medium" if counts[best] >= 2 else "low"
    return result


def generate_candidates(
    founder_name: str,
    domain: str,
    pattern: EmailPattern,
    *,
    max_candidates: int = 5,
) -> list[InferredCandidate]:
    if not founder_name or not pattern.pattern:
        return []

    first, last = _first_last(founder_name)
    if not first:
        return []

    builders = {
        "first": [first],
        "first.last": [f"{first}.{last}"] if last else [],
        "firstlast": [f"{first}{last}"] if last else [],
        "flast": [f"{first[0]}{last}"] if last and first else [],
        "firstl": [f"{first}{last[0]}"] if last else [],
        "last": [last] if last else [],
        "first_last": [f"{first}_{last}"] if last else [],
    }
    locals_list = builders.get(pattern.pattern or "", [])
    dom = domain.lower().removeprefix("www.").split("/")[0]
    out: list[InferredCandidate] = []
    for rank, local in enumerate(locals_list[:max_candidates], start=1):
        if not local:
            continue
        out.append(InferredCandidate(email=f"{local}@{dom}", rank=rank))
    return out


def pattern_from_published(
    published: list[PublishedEmail],
    founder_name: str | None,
    domain: str,
) -> tuple[EmailPattern, list[InferredCandidate]]:
    generic = [
        pe.email for pe in published if pe.on_domain and pe.is_generic and not pe.personal_risk
    ]
    samples = [
        pe.email
        for pe in published
        if pe.on_domain and not pe.is_generic and not pe.personal_risk
    ]
    pat = infer_pattern(samples, founder_name)
    if not pat.pattern:
        pat = infer_pattern(generic, founder_name)
    candidates = generate_candidates(founder_name or "", domain, pat) if founder_name else []
    if not candidates and founder_name:
        # No employee sample — suggest common pattern only (low confidence, not published).
        pat.pattern = pat.pattern or "first.last"
        pat.confidence = "low"
        pat.sample_emails = pat.sample_emails or generic[:3]
        candidates = generate_candidates(founder_name, domain, pat)
        extra = generate_candidates(
            founder_name,
            domain,
            EmailPattern(pattern="first", confidence="low"),
        )
        for c in extra:
            if c.email not in {x.email for x in candidates}:
                candidates.append(InferredCandidate(email=c.email, rank=len(candidates) + 1))
    return pat, candidates