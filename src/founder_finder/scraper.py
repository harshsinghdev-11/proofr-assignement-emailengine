from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

from founder_finder.json_ld import extract_founders_from_html

USER_AGENT = (
    "Mozilla/5.0 (compatible; FounderFinder/0.1; +https://github.com/local/founder-finder)"
)

LIGHT_PATHS = (
    "/",
    "/contact",
    "/contact-us",
    "/about",
    "/about-us",
)

COMMON_PATHS = (
    "/about",
    "/about-us",
    "/aboutus",
    "/company",
    "/team",
    "/our-team",
    "/leadership",
    "/our-story",
    "/story",
    "/who-we-are",
    "/contact",
    "/contact-us",
    "/press",
    "/media",
    "/media-kit",
    "/careers",
    "/jobs",
    "/privacy",
    "/privacy-policy",
    "/terms",
    "/terms-of-service",
    "/legal",
    "/blog",
)

FOUNDER_LINK_RE = re.compile(
    r"(founder|co-?founder|our story|about us|leadership|team|who we are|"
    r"contact|press|media|careers|privacy|terms|legal|blog)",
    re.I,
)


@dataclass
class PageContent:
    url: str
    title: str
    text: str
    html: str = ""
    error: str | None = None


@dataclass
class ScrapeResult:
    base_url: str
    company_name: str
    pages: list[PageContent] = field(default_factory=list)
    json_ld_founders: list[str] = field(default_factory=list)
    json_ld_evidence: list[str] = field(default_factory=list)

    @property
    def combined_text(self) -> str:
        chunks: list[str] = []
        for p in self.pages:
            if p.text and not p.error:
                chunks.append(f"--- {p.url} ---\n{p.text}")
        return "\n\n".join(chunks)


def normalize_base(url: str) -> str:
    parsed = urlparse(url.strip())
    if not parsed.scheme:
        parsed = urlparse("https://" + url.strip())
    if not parsed.netloc:
        raise ValueError(f"Invalid URL: {url!r}")
    return f"{parsed.scheme}://{parsed.netloc}"


def canonical_page_key(url: str) -> str:
    parsed = urlparse(url)
    host = parsed.netloc.lower().removeprefix("www.")
    path = parsed.path.rstrip("/") or "/"
    return f"{host}{path}"


def _same_site(base: str, link: str) -> bool:
    b = urlparse(base).netloc.lower().removeprefix("www.")
    l = urlparse(link).netloc.lower().removeprefix("www.")
    return b == l


def html_to_text(html: str) -> tuple[str, str]:
    soup = BeautifulSoup(html, "lxml")
    for tag in soup(["script", "style", "noscript", "svg"]):
        tag.decompose()
    title = (soup.title.string or "").strip() if soup.title else ""
    text = soup.get_text(separator="\n", strip=True)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return title, text


def discover_urls(client: httpx.Client, base_url: str, homepage_html: str) -> list[str]:
    seen: set[str] = set()
    ordered: list[str] = []

    def add(u: str) -> None:
        key = canonical_page_key(u)
        if key in seen:
            return
        seen.add(key)
        ordered.append(u.split("#")[0])

    add(base_url)

    for path in COMMON_PATHS:
        add(urljoin(base_url + "/", path.lstrip("/")))

    soup = BeautifulSoup(homepage_html, "lxml")
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if not href or href.startswith(("#", "mailto:", "tel:", "javascript:")):
            continue
        full = urljoin(base_url + "/", href)
        if not _same_site(base_url, full):
            continue
        label = (a.get_text() or "") + " " + href
        if FOUNDER_LINK_RE.search(label):
            add(full)

    return ordered[:20]


def guess_company_name(pages: list[PageContent], base_url: str) -> str:
    for p in pages:
        if p.title and not p.error:
            name = re.sub(r"\s*[\|–-].*$", "", p.title).strip()
            if name and len(name) < 80:
                return name
    return urlparse(base_url).netloc.removeprefix("www.")


def fetch_site_light(url: str, timeout: float = 15.0) -> ScrapeResult:
    """Homepage plus a few high-signal paths (Loop 1)."""
    base_url = normalize_base(url)
    pages: list[PageContent] = []
    fetched_keys: set[str] = set()
    all_json_founders: list[str] = []
    all_json_evidence: list[str] = []
    headers = {"User-Agent": USER_AGENT, "Accept": "text/html,application/xhtml+xml"}

    with httpx.Client(follow_redirects=True, timeout=timeout, headers=headers) as client:
        homepage_html = ""
        try:
            home = client.get(base_url)
            home.raise_for_status()
            homepage_html = home.text
            final_url = str(home.url)
            fetched_keys.add(canonical_page_key(final_url))
            title, text = html_to_text(homepage_html)
            pages.append(PageContent(url=final_url, title=title, text=text, html=homepage_html))
            jf, je = extract_founders_from_html(homepage_html)
            all_json_founders.extend(jf)
            all_json_evidence.extend(je)
        except Exception as e:
            pages.append(PageContent(url=base_url, title="", text="", error=str(e)))
            return ScrapeResult(
                base_url=base_url,
                company_name=urlparse(base_url).netloc,
                pages=pages,
            )

        for path in LIGHT_PATHS:
            if path == "/":
                continue
            target = urljoin(base_url + "/", path.lstrip("/"))
            if canonical_page_key(target) in fetched_keys:
                continue
            try:
                resp = client.get(target)
                if resp.status_code >= 400:
                    continue
                final_key = canonical_page_key(str(resp.url))
                if final_key in fetched_keys:
                    continue
                fetched_keys.add(final_key)
                ctype = resp.headers.get("content-type", "")
                if "text/html" not in ctype and "application/xhtml" not in ctype:
                    continue
                html = resp.text
                jf, je = extract_founders_from_html(html)
                all_json_founders.extend(jf)
                all_json_evidence.extend(je)
                title, text = html_to_text(html)
                if len(text) < 80:
                    continue
                pages.append(PageContent(url=str(resp.url), title=title, text=text, html=html))
            except Exception:
                continue

    company = guess_company_name(pages, base_url)
    seen_j: set[str] = set()
    unique_jf: list[str] = []
    for n in all_json_founders:
        k = n.lower()
        if k in seen_j:
            continue
        seen_j.add(k)
        unique_jf.append(n)

    return ScrapeResult(
        base_url=base_url,
        company_name=company,
        pages=pages,
        json_ld_founders=unique_jf,
        json_ld_evidence=all_json_evidence[:10],
    )


def discover_github_org_from_html(html: str) -> str:
    for m in re.finditer(r"https?://github\.com/([A-Za-z0-9_.-]+)", html or ""):
        org = m.group(1).strip("/").split("/")[0]
        if org.lower() not in ("orgs", "topics", "features", "login", "signup", "about"):
            return org
    return ""


def fetch_site(url: str, timeout: float = 20.0) -> ScrapeResult:
    base_url = normalize_base(url)
    pages: list[PageContent] = []
    homepage_html = ""
    fetched_keys: set[str] = set()
    all_json_founders: list[str] = []
    all_json_evidence: list[str] = []

    headers = {"User-Agent": USER_AGENT, "Accept": "text/html,application/xhtml+xml"}

    with httpx.Client(
        follow_redirects=True,
        timeout=timeout,
        headers=headers,
    ) as client:
        try:
            home = client.get(base_url)
            home.raise_for_status()
            homepage_html = home.text
            final_url = str(home.url)
            fetched_keys.add(canonical_page_key(final_url))
            title, text = html_to_text(homepage_html)
            pages.append(PageContent(url=final_url, title=title, text=text, html=homepage_html))
            jf, je = extract_founders_from_html(homepage_html)
            all_json_founders.extend(jf)
            all_json_evidence.extend(je)
        except Exception as e:
            pages.append(PageContent(url=base_url, title="", text="", error=str(e)))
            return ScrapeResult(
                base_url=base_url,
                company_name=urlparse(base_url).netloc,
                pages=pages,
            )

        targets = discover_urls(client, base_url, homepage_html)

        for target in targets:
            if canonical_page_key(target) in fetched_keys:
                continue
            try:
                resp = client.get(target)
                if resp.status_code >= 400:
                    continue
                final_key = canonical_page_key(str(resp.url))
                if final_key in fetched_keys:
                    continue
                fetched_keys.add(final_key)

                ctype = resp.headers.get("content-type", "")
                if "text/html" not in ctype and "application/xhtml" not in ctype:
                    continue
                html = resp.text
                jf, je = extract_founders_from_html(html)
                all_json_founders.extend(jf)
                all_json_evidence.extend(je)
                title, text = html_to_text(html)
                if len(text) < 80:
                    continue
                pages.append(PageContent(url=str(resp.url), title=title, text=text, html=html))
            except Exception:
                continue

    company = guess_company_name(pages, base_url)

    # dedupe json ld founders
    seen_j: set[str] = set()
    unique_jf: list[str] = []
    for n in all_json_founders:
        k = n.lower()
        if k in seen_j:
            continue
        seen_j.add(k)
        unique_jf.append(n)

    return ScrapeResult(
        base_url=base_url,
        company_name=company,
        pages=pages,
        json_ld_founders=unique_jf,
        json_ld_evidence=all_json_evidence[:10],
    )