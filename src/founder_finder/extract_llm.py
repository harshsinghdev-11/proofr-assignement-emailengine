from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass

import httpx

SYSTEM_PROMPT = """You identify company founders from scraped website text and search snippets.
Return ONLY valid JSON with this shape:
{"founders": ["Full Name", ...], "confidence": "low"|"medium"|"high", "notes": "short rationale"}
Rules:
- List people explicitly described as founder or co-founder, or "founded by".
- Do not list current CEOs unless they are also called founder.
- If unknown, founders=[] and confidence=low.
"""

DEFAULT_OLLAMA_HOST = "http://localhost:11434"
DEFAULT_OLLAMA_MODEL = "qwen2.5:3b"


@dataclass
class LlmExtraction:
    founders: list[str]
    confidence: str
    notes: str
    provider: str = "ollama"
    used: bool = True


def _parse_llm_json(raw: str) -> dict | None:
    raw = raw.strip()
    if not raw:
        return None
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        pass
    m = re.search(r"\{[\s\S]*\}", raw)
    if m:
        try:
            return json.loads(m.group(0))
        except json.JSONDecodeError:
            return None
    return None


def _ollama_chat(host: str, model: str, user: str, *, system: str | None = None) -> str | None:
    url = f"{host.rstrip('/')}/api/chat"
    payload = {
        "model": model,
        "stream": False,
        "format": "json",
        "messages": [
            {"role": "system", "content": system or SYSTEM_PROMPT},
            {"role": "user", "content": user},
        ],
        "options": {"temperature": 0},
    }
    try:
        with httpx.Client(timeout=120.0) as client:
            resp = client.post(url, json=payload)
            resp.raise_for_status()
            data = resp.json()
            return str(data.get("message", {}).get("content") or "")
    except Exception:
        return None


def extract_with_llm(
    company_name: str,
    domain: str,
    combined_text: str,
    search_blob: str,
    model: str | None = None,
) -> LlmExtraction | None:
    host = os.environ.get("OLLAMA_HOST", DEFAULT_OLLAMA_HOST)
    model = model or os.environ.get("OLLAMA_MODEL", DEFAULT_OLLAMA_MODEL)

    site = combined_text[:10000]
    search = search_blob[:5000]
    user = (
        f"Company: {company_name}\nDomain: {domain}\n\n"
        f"WEBSITE TEXT:\n{site}\n\nSEARCH SNIPPETS:\n{search}"
    )

    raw = _ollama_chat(host, model, user)
    if not raw:
        return None

    data = _parse_llm_json(raw)
    if not data:
        return None

    founders = data.get("founders") or []
    if not isinstance(founders, list):
        founders = []
    founders = [str(f).strip() for f in founders if str(f).strip()]

    confidence = str(data.get("confidence") or "low").lower()
    if confidence not in ("low", "medium", "high"):
        confidence = "low"

    notes = str(data.get("notes") or "").strip()
    return LlmExtraction(
        founders=founders,
        confidence=confidence,
        notes=notes,
        provider="ollama",
    )


EMAIL_ATTR_SYSTEM = """You assign founder business emails using ONLY addresses from the candidate list.
Return ONLY valid JSON:
{"assignments": [{"founder": "Full Name", "email": "exact@from-list.com" or null, "reason": "brief"}]}
Rules:
- email MUST be null or exactly one string from candidates (same spelling).
- Only assign when evidence in snippet ties that email to that founder.
- Do not invent addresses. Generic inboxes (hello@, press@) should be null for founders.
"""


def attribute_emails_with_llm(
    company_name: str,
    founders: list[str],
    candidates: list,
    model: str | None = None,
) -> dict[str, tuple[str | None, list[str]]] | None:
    from founder_finder.emails import PublishedEmail

    host = os.environ.get("OLLAMA_HOST", DEFAULT_OLLAMA_HOST)
    model = model or os.environ.get("OLLAMA_MODEL", DEFAULT_OLLAMA_MODEL)

    cand_emails = {
        pe.email
        for pe in candidates
        if isinstance(pe, PublishedEmail) and pe.on_domain and not pe.is_generic and not pe.personal_risk
    }
    if not cand_emails or not founders:
        return None

    lines = []
    for pe in candidates:
        if not isinstance(pe, PublishedEmail) or pe.email not in cand_emails:
            continue
        lines.append(f"- {pe.email} | {pe.snippet[:200]} | {pe.source_url}")

    user = (
        f"Company: {company_name}\nFounders: {', '.join(founders)}\n\n"
        f"CANDIDATE EMAILS:\n" + "\n".join(lines)
    )

    url = f"{host.rstrip('/')}/api/chat"
    payload = {
        "model": model,
        "stream": False,
        "format": "json",
        "messages": [
            {"role": "system", "content": EMAIL_ATTR_SYSTEM},
            {"role": "user", "content": user},
        ],
        "options": {"temperature": 0},
    }
    try:
        with httpx.Client(timeout=120.0) as client:
            resp = client.post(url, json=payload)
            resp.raise_for_status()
            raw = str(resp.json().get("message", {}).get("content") or "")
    except Exception:
        return None

    data = _parse_llm_json(raw)
    if not data:
        return None

    out: dict[str, tuple[str | None, list[str]]] = {}
    for item in data.get("assignments") or []:
        if not isinstance(item, dict):
            continue
        name = str(item.get("founder") or "").strip()
        email = item.get("email")
        if email is not None:
            email = str(email).strip().lower()
            if email not in cand_emails:
                email = None
        reason = str(item.get("reason") or "").strip()
        if name:
            out[name] = (email, [f"Ollama: {reason}"] if reason else [])
    return out or None