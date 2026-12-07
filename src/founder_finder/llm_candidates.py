from __future__ import annotations

import os
from dataclasses import dataclass, field

from founder_finder.emails import GENERIC_LOCAL_PARTS, classify_email
from founder_finder.extract_llm import DEFAULT_OLLAMA_HOST, DEFAULT_OLLAMA_MODEL, _ollama_chat, _parse_llm_json
from founder_finder.knowledge import KnowledgeBundle

EMAIL_SUGGEST_SYSTEM = """You suggest plausible business email addresses for ONE founder at ONE company.
Return ONLY valid JSON matching the schema. Do not invent evidence URLs.
Rules:
- Every suggestion MUST use the exact company domain given.
- Prefer formats consistent with SAMPLE EMAILS and PATTERN HINT.
- Use FOUNDER NAME to choose local-part (first, first.last, firstlast, flast, etc.).
- Do NOT suggest freemail (gmail, yahoo, outlook, etc.).
- Do NOT suggest generic inboxes (hello, info, contact, sales, support, careers, join, press).
- Maximum 8 suggestions, ordered most likely first.
- If insufficient context, return suggestions=[] and confidence=low.
- These are hypotheses for SMTP verification, NOT proof of publication."""


@dataclass
class LlmEmailSuggestions:
    suggestions: list[dict] = field(default_factory=list)
    overall_confidence: str = "low"
    notes: str = ""
    pass_kind: str = "light"
    used: bool = False
    warning: str | None = None


def _validate_suggestion(email: str, domain: str) -> bool:
    e = email.lower().strip()
    if "@" not in e:
        return False
    local, dom = e.split("@", 1)
    dom = dom.split("/")[0]
    want = domain.lower().removeprefix("www.")
    if dom != want:
        return False
    base_local = local.split("+", 1)[0]
    if base_local in GENERIC_LOCAL_PARTS:
        return False
    _, is_generic, personal = classify_email(e, want)
    return not is_generic and not personal


def suggest_emails_with_llm(
    founder_name: str,
    domain: str,
    company_name: str,
    bundle: KnowledgeBundle,
    pattern: dict,
    *,
    pass_kind: str = "light",
    model: str | None = None,
) -> LlmEmailSuggestions:
    result = LlmEmailSuggestions(pass_kind=pass_kind)
    host = os.environ.get("OLLAMA_HOST", DEFAULT_OLLAMA_HOST)
    model = model or os.environ.get("OLLAMA_MODEL", DEFAULT_OLLAMA_MODEL)

    dom = domain.lower().removeprefix("www.")
    samples = []
    for pe in bundle.published:
        if pe.on_domain:
            samples.append(pe.email)
    samples = list(dict.fromkeys(samples))[:10]

    pub_lines = []
    for pe in bundle.published:
        if not pe.on_domain or pe.is_generic:
            continue
        pub_lines.append(f"- {pe.email} | {pe.snippet[:160]} | {pe.source_url}")

    git_lines = [f"- {h.email} | {h.author}" for h in bundle.git_hints[:20]] or ["none"]

    user = (
        f"FOUNDER NAME: {founder_name}\n"
        f"COMPANY: {company_name}\n"
        f"DOMAIN: {dom}  (use only @{dom})\n\n"
        f"PATTERN HINT: {pattern.get('pattern')} (confidence: {pattern.get('confidence')})\n"
        f"SAMPLE ON-DOMAIN EMAILS: {', '.join(samples) or 'none'}\n\n"
        f"PUBLISHED CANDIDATES ALREADY SEEN:\n"
        + ("\n".join(pub_lines) if pub_lines else "none")
        + "\n\nGIT LOG HINTS:\n"
        + "\n".join(git_lines)
        + "\n\nKNOWLEDGE EXCERPTS:\n"
        + bundle.excerpt_blob(max_total=12000 if pass_kind == "rich" else 8000)
        + "\n\nTASK: Suggest up to 8 likely personal business emails for FOUNDER NAME only."
    )

    raw = _ollama_chat(host, model, user, system=EMAIL_SUGGEST_SYSTEM)  # noqa: uses email-suggest prompt
    if not raw:
        result.warning = "ollama_unavailable"
        return result

    data = _parse_llm_json(raw)
    if not data:
        result.warning = "ollama_invalid_json"
        return result

    result.overall_confidence = str(data.get("overall_confidence") or "low").lower()
    result.notes = str(data.get("notes") or "").strip()
    result.used = True

    for item in data.get("suggestions") or []:
        if not isinstance(item, dict):
            continue
        email = str(item.get("email") or "").strip()
        if not _validate_suggestion(email, dom):
            continue
        result.suggestions.append(
            {
                "email": email.lower(),
                "confidence": str(item.get("confidence") or "low"),
                "reason": str(item.get("reason") or ""),
                "local_part_style": str(item.get("local_part_style") or ""),
                "llm_pass": pass_kind,
            }
        )
    return result