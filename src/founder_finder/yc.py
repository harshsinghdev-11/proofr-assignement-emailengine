from __future__ import annotations

from dataclasses import dataclass, field

import httpx

from founder_finder.emails import extract_emails_from_html
from founder_finder.yc_index import founders_from_yc_html, lookup_yc_by_domain
from founder_finder.scraper import USER_AGENT


@dataclass
class YCMatch:
    matched: bool
    url: str | None = None
    batch: str | None = None
    name: str | None = None
    slug: str | None = None
    founders: list[str] = field(default_factory=list)
    published_emails: list = field(default_factory=list)
    evidence: list[str] = field(default_factory=list)
    source: str = "index"


def lookup_yc(
    company_domain: str,
    company_name: str,
    ddg_search_fn=None,
) -> YCMatch:
    """Resolve YC via local domain index, then scrape company page."""
    bare = company_domain.split("/")[0].removeprefix("www.")
    rec = lookup_yc_by_domain(bare)
    if not rec or not rec.get("yc_url"):
        return YCMatch(matched=False)

    yc_url = str(rec["yc_url"])
    batch = rec.get("batch")
    slug = rec.get("slug")

    try:
        with httpx.Client(
            follow_redirects=True,
            timeout=20.0,
            headers={"User-Agent": USER_AGENT},
        ) as client:
            resp = client.get(yc_url)
            resp.raise_for_status()
            html = resp.text
    except Exception:
        return YCMatch(
            matched=True,
            url=yc_url,
            batch=batch,
            name=rec.get("name"),
            slug=slug,
            evidence=[f"YC index: {yc_url}"],
            source="index",
        )

    bare_dom = bare.lower()
    if bare_dom not in html.lower() and f"https://{bare_dom}" not in html.lower():
        return YCMatch(matched=False)

    founders = founders_from_yc_html(html)
    emails = extract_emails_from_html(html, yc_url, bare, text=None)
    evidence = [f"YC: {yc_url}"]
    if founders:
        evidence.append(f"YC founders: {', '.join(founders[:6])}")

    return YCMatch(
        matched=True,
        url=yc_url,
        batch=batch,
        name=rec.get("name") or company_name,
        slug=slug,
        founders=founders,
        published_emails=emails,
        evidence=evidence,
        source="index+scrape",
    )