from __future__ import annotations

import re
from urllib.parse import urljoin, urlparse

import httpx

from founder_finder.emails import PublishedEmail, extract_emails_from_html
from founder_finder.knowledge import KnowledgeBundle
from founder_finder.scraper import USER_AGENT, canonical_page_key, html_to_text

POST_IN_PATH = re.compile(r"/(blog|posts|news)/[^/]+", re.I)


def enrich_from_blogs(
    bundle: KnowledgeBundle,
    base_url: str,
    domain: str,
    founder_name: str,
    *,
    max_posts: int = 6,
    client: httpx.Client | None = None,
) -> tuple[list[PublishedEmail], list[str]]:
    emails: list[PublishedEmail] = []
    errors: list[str] = []
    owned = client is None
    if owned:
        client = httpx.Client(
            follow_redirects=True,
            timeout=20.0,
            headers={"User-Agent": USER_AGENT},
        )
    assert client is not None

    try:
        post_urls: list[str] = []
        for ex in bundle.excerpts:
            if POST_IN_PATH.search(urlparse(ex.url).path):
                post_urls.append(ex.url)

        seeds = [base_url.rstrip("/") + "/blog", base_url.rstrip("/") + "/blog/"]
        for index_url in seeds:
            try:
                resp = client.get(index_url)
                if resp.status_code >= 400:
                    continue
                html = resp.text
                bundle.add_excerpt(str(resp.url), html_to_text(html)[1], "blog_index")
                for m in re.finditer(r'href=["\']([^"\']+)["\']', html):
                    href = m.group(1)
                    if not href or href.startswith("#"):
                        continue
                    full = urljoin(str(resp.url), href)
                    if urlparse(full).netloc.split(":")[0].lower().removeprefix("www.") != domain:
                        continue
                    if POST_IN_PATH.search(urlparse(full).path) and full not in post_urls:
                        post_urls.append(full.split("#")[0])
            except Exception as e:
                errors.append(f"blog_index:{e}")

        for post_url in post_urls[:max_posts]:
            try:
                resp = client.get(post_url)
                if resp.status_code >= 400:
                    continue
                html = resp.text
                title, text = html_to_text(html)
                if founder_name.lower() in text.lower() or founder_name.split()[0].lower() in text.lower():
                    bundle.add_excerpt(str(resp.url), text, "blog_post")
                emails.extend(extract_emails_from_html(html, str(resp.url), domain, text=text))
            except Exception as e:
                errors.append(f"blog_post:{e}")
    finally:
        if owned:
            client.close()

    return emails, errors