from __future__ import annotations

import re

from founder_finder.emails import PublishedEmail

FOUNDER_NEAR_RE = re.compile(
    r"\b(co-?founder|founder|ceo|chief executive)\b",
    re.I,
)


def _name_parts(name: str) -> set[str]:
    parts = re.findall(r"[a-z]+", name.lower())
    return {p for p in parts if len(p) > 1}


def _local_matches_founder(local: str, founder_name: str) -> bool:
    local = local.split("+", 1)[0].lower()
    parts = _name_parts(founder_name)
    if not parts:
        return False
    first = next(iter(parts))
    last = list(parts)[-1] if len(parts) > 1 else ""
    patterns = {first, f"{first}.{last}", f"{first}{last}", f"{first}_{last}", f"{first[0]}{last}"}
    patterns = {p for p in patterns if p and len(p) > 2}
    return local in patterns or local.startswith(first + ".") or local == first


def _snippet_links_founder(snippet: str, founder_name: str) -> bool:
    sn = snippet.lower()
    name_l = founder_name.lower()
    if name_l not in sn:
        return False
    return bool(FOUNDER_NEAR_RE.search(sn)) or "@" in sn


def pick_founder_email(
    founder_name: str,
    candidates: list[PublishedEmail],
    *,
    business_domain_only: bool = True,
) -> tuple[str | None, list[str]]:
    """Returns (email, evidence_strings). Published attribution only."""
    evidence: list[str] = []
    ranked: list[tuple[int, PublishedEmail]] = []

    for pe in candidates:
        if pe.personal_risk:
            continue
        if business_domain_only and not pe.on_domain:
            continue
        if pe.is_generic:
            continue

        score = 0
        local = pe.email.split("@", 1)[0]
        if _local_matches_founder(local, founder_name):
            score += 10
        if _snippet_links_founder(pe.snippet, founder_name):
            score += 8
        if score > 0:
            ranked.append((score, pe))

    ranked.sort(key=lambda x: (-x[0], x[1].email))
    if not ranked:
        return None, evidence

    best = ranked[0][1]
    ev = f"{best.source_url}: …{best.snippet[:200]}…"
    evidence.append(ev)
    return best.email, evidence


def pick_emails_for_founders(
    founders: list[str],
    all_published: list[PublishedEmail],
) -> dict[str, tuple[str | None, list[str]]]:
    out: dict[str, tuple[str | None, list[str]]] = {}
    used: set[str] = set()
    for name in founders:
        pool = [p for p in all_published if p.email not in used]
        email, ev = pick_founder_email(name, pool)
        if email:
            used.add(email)
        out[name] = (email, ev)
    return out