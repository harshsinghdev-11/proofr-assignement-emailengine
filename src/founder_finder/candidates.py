from __future__ import annotations

from founder_finder.attribution import _local_matches_founder, pick_founder_email
from founder_finder.emails import PublishedEmail
from founder_finder.pattern import EmailPattern, generate_candidates, pattern_from_published

ORIGIN_RANK = {
    "published": 0,
    "git_log": 1,
    "pattern": 2,
    "llm_suggest": 3,
    "weak_local_match": 4,
}

PATTERN_STYLES = ("first.last", "firstlast", "flast", "first", "firstl", "last", "first_last")


def build_candidate_emails(
    founder_name: str,
    domain: str,
    published: list[PublishedEmail],
    *,
    llm_suggestions: list[dict] | None = None,
    max_pattern_total: int = 12,
) -> tuple[list[dict], dict]:
    """Returns candidate_emails list and email_pattern dict."""
    pat, _legacy = pattern_from_published(published, founder_name, domain)
    pattern_doc = {
        "pattern": pat.pattern,
        "confidence": pat.confidence,
        "sample_emails": pat.sample_emails,
    }

    items: list[dict] = []
    seen: set[str] = set()

    def add(email: str, origin: str, note: str = "", llm_pass: str | None = None, rank_bias: int = 0) -> None:
        e = email.lower().strip()
        if not e or e in seen or "@" not in e:
            return
        seen.add(e)
        entry = {"email": e, "origin": origin, "note": note, "rank_bias": rank_bias}
        if llm_pass:
            entry["llm_pass"] = llm_pass
        items.append(entry)

    email_pub, ev = pick_founder_email(founder_name, published)
    if email_pub:
        add(email_pub, "published", ev[0] if ev else "attributed published")

    for pe in published:
        if pe.personal_risk or pe.is_generic or not pe.on_domain:
            continue
        local = pe.email.split("@", 1)[0]
        if _local_matches_founder(local, founder_name):
            if pe.email == email_pub:
                continue
            add(pe.email, "weak_local_match", pe.snippet[:200] or "local-part match")

    pat_counts = 0
    for style in PATTERN_STYLES:
        if pat_counts >= max_pattern_total:
            break
        stub = EmailPattern(pattern=style, confidence=pat.confidence or "low")
        for c in generate_candidates(founder_name, domain, stub, max_candidates=2):
            add(c.email, "pattern", c.note or f"pattern {style}")
            pat_counts += 1
            if pat_counts >= max_pattern_total:
                break

    for sug in llm_suggestions or []:
        add(
            str(sug.get("email") or ""),
            "llm_suggest",
            str(sug.get("reason") or ""),
            llm_pass=str(sug.get("llm_pass") or ""),
            rank_bias=0 if sug.get("confidence") == "medium" else 1,
        )

    def sort_key(item: dict) -> tuple:
        origin = item.get("origin", "pattern")
        return (
            ORIGIN_RANK.get(origin, 5),
            item.get("rank_bias", 0),
            item["email"],
        )

    items.sort(key=sort_key)
    for i, item in enumerate(items, start=1):
        item["rank"] = i
        item.pop("rank_bias", None)

    return items, pattern_doc