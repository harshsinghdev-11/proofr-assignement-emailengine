from __future__ import annotations

import httpx

from founder_finder.emails import PublishedEmail, extract_emails_from_html
from founder_finder.knowledge import KnowledgeBundle
from founder_finder.scraper import USER_AGENT, html_to_text
from founder_finder.search_web import _dedupe_hits, _duckduckgo_html


def enrich_from_conferences(
    bundle: KnowledgeBundle,
    company_name: str,
    domain: str,
    founder_name: str,
    *,
    max_hits: int = 8,
) -> tuple[list[PublishedEmail], list[str]]:
    emails: list[PublishedEmail] = []
    errors: list[str] = []
    bare = company_name.split(":")[0].strip() or domain.split(".")[0]
    queries = [
        f'"{founder_name}" "{bare}" speaker',
        f'"{founder_name}" "{bare}" conference',
        f"site:sessionize.com {founder_name} {bare}",
    ]

    with httpx.Client(
        follow_redirects=True,
        timeout=20.0,
        headers={"User-Agent": USER_AGENT},
    ) as client:
        hits = []
        for q in queries:
            hits.extend(_duckduckgo_html(client, q, max_results=max_hits))
        hits = _dedupe_hits(hits, max_hits)

        for h in hits:
            try:
                resp = client.get(h.url)
                if resp.status_code >= 400:
                    continue
                html = resp.text
                title, text = html_to_text(html)
                if founder_name.lower() not in text.lower() and bare.lower() not in text.lower():
                    continue
                bundle.add_excerpt(h.url, text, "conference")
                emails.extend(extract_emails_from_html(html, h.url, domain, text=text))
            except Exception as e:
                errors.append(f"conference:{e}")

    return emails, errors