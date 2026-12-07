from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import urlparse

from bs4 import BeautifulSoup

EMAIL_RE = re.compile(
    r"\b[a-zA-Z0-9][a-zA-Z0-9._%+-]*@[a-zA-Z0-9][a-zA-Z0-9.-]*\.[a-zA-Z]{2,}\b"
)

FREEMAIL_DOMAINS = frozenset(
    {
        "gmail.com",
        "googlemail.com",
        "yahoo.com",
        "hotmail.com",
        "outlook.com",
        "live.com",
        "icloud.com",
        "protonmail.com",
        "proton.me",
        "aol.com",
        "mail.com",
        "yandex.com",
        "rediffmail.com",
    }
)

GENERIC_LOCAL_PARTS = frozenset(
    {
        "hello",
        "hi",
        "info",
        "contact",
        "support",
        "help",
        "sales",
        "press",
        "media",
        "pr",
        "careers",
        "jobs",
        "join",
        "hiring",
        "team",
        "admin",
        "office",
        "enquiries",
        "inquiries",
        "billing",
        "legal",
        "privacy",
        "noreply",
        "no-reply",
        "donotreply",
    }
)


@dataclass
class PublishedEmail:
    email: str
    source_url: str
    snippet: str
    on_domain: bool
    is_generic: bool
    personal_risk: bool  # freemail or obvious personal

    def to_dict(self) -> dict:
        return {
            "email": self.email,
            "source_url": self.source_url,
            "snippet": self.snippet[:300],
            "type": "generic" if self.is_generic else "role",
        }


def registrable_domain(host: str) -> str:
    host = host.lower().removeprefix("www.")
    parts = host.split(".")
    if len(parts) >= 2 and parts[-1] in ("uk", "au", "in", "br") and len(parts) >= 3:
        return ".".join(parts[-3:])
    if len(parts) >= 2:
        return ".".join(parts[-2:])
    return host


def email_domain(email: str) -> str:
    return email.rsplit("@", 1)[-1].lower()


def _normalize_email(raw: str) -> str | None:
    e = raw.strip().lower()
    e = e.strip(".,;:\"'<>()[]")
    if not EMAIL_RE.fullmatch(e):
        m = EMAIL_RE.search(e)
        if not m:
            return None
        e = m.group(0).lower()
    if ".." in e or e.endswith(".png") or e.endswith(".jpg"):
        return None
    return e


def _is_generic_local(local: str) -> bool:
    base = local.split("+", 1)[0]
    return base in GENERIC_LOCAL_PARTS


def classify_email(email: str, company_domain: str) -> tuple[bool, bool, bool]:
    """Returns on_domain, is_generic, personal_risk."""
    dom = email_domain(email)
    company_reg = registrable_domain(company_domain.split("/")[0])
    email_reg = registrable_domain(dom)
    on_domain = email_reg == company_reg or dom.endswith("." + company_reg)
    personal = dom in FREEMAIL_DOMAINS
    local = email.split("@", 1)[0]
    generic = _is_generic_local(local)
    return on_domain, generic, personal


def _snippet_around(text: str, email: str, radius: int = 120) -> str:
    idx = text.lower().find(email.lower())
    if idx < 0:
        return ""
    start = max(0, idx - radius)
    end = min(len(text), idx + len(email) + radius)
    return re.sub(r"\s+", " ", text[start:end]).strip()


def extract_emails_from_text(
    text: str,
    source_url: str,
    company_domain: str,
) -> list[PublishedEmail]:
    found: list[PublishedEmail] = []
    seen: set[str] = set()
    for m in EMAIL_RE.finditer(text):
        norm = _normalize_email(m.group(0))
        if not norm or norm in seen:
            continue
        seen.add(norm)
        on_domain, is_generic, personal = classify_email(norm, company_domain)
        found.append(
            PublishedEmail(
                email=norm,
                source_url=source_url,
                snippet=_snippet_around(text, norm),
                on_domain=on_domain,
                is_generic=is_generic,
                personal_risk=personal,
            )
        )
    return found


def extract_emails_from_html(
    html: str,
    source_url: str,
    company_domain: str,
    text: str | None = None,
) -> list[PublishedEmail]:
    emails = extract_emails_from_text(text or "", source_url, company_domain)
    seen = {e.email for e in emails}

    soup = BeautifulSoup(html, "lxml")
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if not href.lower().startswith("mailto:"):
            continue
        addr = href.split(":", 1)[1].split("?", 1)[0]
        norm = _normalize_email(addr)
        if not norm or norm in seen:
            continue
        seen.add(norm)
        on_domain, is_generic, personal = classify_email(norm, company_domain)
        label = (a.get_text() or "").strip()
        snip = label or _snippet_around(soup.get_text(" ", strip=True), norm)
        emails.append(
            PublishedEmail(
                email=norm,
                source_url=source_url,
                snippet=snip[:300],
                on_domain=on_domain,
                is_generic=is_generic,
                personal_risk=personal,
            )
        )
    if not text:
        emails.extend(
            e
            for e in extract_emails_from_text(soup.get_text("\n", strip=True), source_url, company_domain)
            if e.email not in seen
        )
    return emails