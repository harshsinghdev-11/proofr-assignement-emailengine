from __future__ import annotations

from founder_finder.emails import PublishedEmail, extract_emails_from_text, registrable_domain
from founder_finder.search_web import SearchHit, _dedupe_hits, _duckduckgo_html
from founder_finder.scraper import USER_AGENT

import httpx

PRESS_SITES = (
    "yourstory.com",
    "inc42.com",
    "entrackr.com",
)


def search_press_emails(
    company_name: str,
    company_domain: str,
    max_per_site: int = 3,
) -> tuple[list[PublishedEmail], list[SearchHit]]:
    bare = company_name.strip()
    domain = registrable_domain(company_domain.split("/")[0])
    hits: list[SearchHit] = []
    emails: list[PublishedEmail] = []

    with httpx.Client(
        follow_redirects=True,
        timeout=20.0,
        headers={"User-Agent": USER_AGENT},
    ) as client:
        for site in PRESS_SITES:
            q = f'site:{site} "{bare}" email'
            if len(bare) < 3:
                q = f"site:{site} {domain}"
            site_hits = _duckduckgo_html(client, q, max_results=max_per_site)
            hits.extend(site_hits)
            for h in site_hits:
                for pe in extract_emails_from_text(h.snippet, h.url, domain):
                    if pe.on_domain or not pe.personal_risk:
                        pe.snippet = h.snippet[:300]
                        emails.append(pe)

    hits = _dedupe_hits(hits, 12)
    seen: set[str] = set()
    unique: list[PublishedEmail] = []
    for pe in emails:
        if pe.email in seen:
            continue
        seen.add(pe.email)
        unique.append(pe)
    return unique, hits