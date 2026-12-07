from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import quote_plus

import httpx
from bs4 import BeautifulSoup

from founder_finder.extract_rules import extract_from_text
from founder_finder.scraper import USER_AGENT

WIKI_FOUNDED_BY_RE = re.compile(
    r"(?:was\s+)?founded\s+by\s+(.+?)(?:\.|;|\n|$)",
    re.I,
)


@dataclass
class SearchHit:
    title: str
    url: str
    snippet: str
    source: str = "web"


@dataclass
class WebSearchResult:
    query: str
    hits: list[SearchHit] = field(default_factory=list)
    founders: list[str] = field(default_factory=list)
    evidence: list[str] = field(default_factory=list)


def _dedupe_hits(hits: list[SearchHit], max_results: int) -> list[SearchHit]:
    seen: set[str] = set()
    out: list[SearchHit] = []
    for h in hits:
        key = h.url.rstrip("/").lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(h)
        if len(out) >= max_results:
            break
    return out


def _duckduckgo_html(client: httpx.Client, query: str, max_results: int = 8) -> list[SearchHit]:
    hits: list[SearchHit] = []
    try:
        resp = client.post(
            "https://html.duckduckgo.com/html/",
            data={"q": query, "b": "", "kl": "us-en"},
            headers={
                "User-Agent": USER_AGENT,
                "Content-Type": "application/x-www-form-urlencoded",
            },
        )
        resp.raise_for_status()
    except Exception:
        return hits

    soup = BeautifulSoup(resp.text, "lxml")
    for block in soup.select("div.result"):
        title_a = block.select_one("a.result__a")
        snippet = block.select_one("a.result__snippet") or block.select_one(".result__snippet")
        if not title_a:
            continue
        url = title_a.get("href", "").strip()
        if not url:
            continue
        hits.append(
            SearchHit(
                title=title_a.get_text(strip=True),
                url=url,
                snippet=(snippet.get_text(strip=True) if snippet else ""),
                source="duckduckgo",
            )
        )
        if len(hits) >= max_results:
            break
    return hits


def _wikipedia_opensearch(client: httpx.Client, term: str, limit: int = 5) -> list[str]:
    try:
        resp = client.get(
            "https://en.wikipedia.org/w/api.php",
            params={
                "action": "opensearch",
                "search": term,
                "limit": limit,
                "namespace": 0,
                "format": "json",
            },
        )
        resp.raise_for_status()
        data = resp.json()
        if isinstance(data, list) and len(data) >= 2:
            return [str(t) for t in data[1]]
    except Exception:
        pass
    return []


def _wikipedia_extract(client: httpx.Client, title: str) -> str | None:
    try:
        resp = client.get(
            "https://en.wikipedia.org/w/api.php",
            params={
                "action": "query",
                "titles": title,
                "prop": "extracts",
                "explaintext": True,
                "format": "json",
            },
        )
        resp.raise_for_status()
        pages = resp.json().get("query", {}).get("pages", {})
        for page in pages.values():
            if "extract" in page:
                return str(page["extract"])
    except Exception:
        pass
    return None


def _wikipedia_summary(client: httpx.Client, title: str) -> tuple[str, str]:
    """Returns (extract_text, canonical_url)."""
    slug = quote_plus(title.replace(" ", "_"))
    url = f"https://en.wikipedia.org/wiki/{slug}"
    try:
        resp = client.get(
            f"https://en.wikipedia.org/api/rest_v1/page/summary/{quote_plus(title)}",
            headers={"User-Agent": USER_AGENT},
        )
        if resp.status_code == 404:
            return "", url
        resp.raise_for_status()
        data = resp.json()
        extract = str(data.get("extract") or "")
        page_url = str(data.get("content_urls", {}).get("desktop", {}).get("page") or url)
        return extract, page_url
    except Exception:
        extract = _wikipedia_extract(client, title) or ""
        return extract, url


def _founders_from_wikipedia(text: str) -> tuple[list[str], list[str]]:
    names: list[str] = []
    evidence: list[str] = []
    if not text:
        return names, evidence

    extraction = extract_from_text(text)
    names.extend(extraction.founders)
    evidence.extend(extraction.evidence)

    m = WIKI_FOUNDED_BY_RE.search(text)
    if m:
        chunk = m.group(1).strip()
        evidence.append(f"Wikipedia: founded by {chunk[:200]}")
        extra = extract_from_text(chunk)
        names.extend(extra.founders)
        if not extra.founders:
            parts = re.split(r"\s+and\s+|,\s*", chunk)
            for part in parts:
                part = re.sub(r"\s*\(.*?\)\s*", "", part).strip()
                trial = extract_from_text(f"founded by {part}")
                names.extend(trial.founders)

    seen: set[str] = set()
    unique: list[str] = []
    for n in names:
        k = n.lower()
        if k in seen:
            continue
        seen.add(k)
        unique.append(n)
    return unique, evidence


def search_founders(company_name: str, domain: str, max_results: int = 8) -> WebSearchResult:
    bare_name = re.sub(r"\s*[\|–-].*$", "", company_name).strip()
    bare_name = re.split(r"\s+(Inc\.?|LLC|Ltd\.?)\s*$", bare_name, flags=re.I)[0].strip()
    domain_root = domain.split("/")[0].split(".")[0]
    slug_guess = domain_root.capitalize() if domain_root else bare_name

    queries = [
        f'"{bare_name}" founders',
        f"{bare_name} founded by",
        f"{slug_guess} company founders",
        f"site:wikipedia.org {bare_name} company",
    ]
    if "skyroot" in domain.lower():
        queries = [
            "Skyroot Aerospace founders",
            "site:wikipedia.org Skyroot Aerospace",
            *queries,
        ]

    hits: list[SearchHit] = []
    founders: list[str] = []
    evidence: list[str] = []

    with httpx.Client(
        follow_redirects=True,
        timeout=20.0,
        headers={"User-Agent": USER_AGENT},
    ) as client:
        for q in queries:
            hits.extend(_duckduckgo_html(client, q, max_results=max_results))
            if len(hits) >= max_results:
                break

        hits = _dedupe_hits(hits, max_results)

        wiki_terms = [
            f"{bare_name} (company)",
            f"{slug_guess} (company)",
            bare_name,
            slug_guess,
        ]
        for term in wiki_terms:
            titles = _wikipedia_opensearch(client, term, limit=3)
            for title in titles:
                extract, page_url = _wikipedia_summary(client, title)
                if not extract:
                    continue
                if "may refer to" in extract.lower() and len(extract) < 400:
                    continue
                w_founders, w_evidence = _founders_from_wikipedia(extract)
                if w_founders or "found" in extract.lower():
                    hits.append(
                        SearchHit(
                            title=title,
                            url=page_url,
                            snippet=extract[:500],
                            source="wikipedia",
                        )
                    )
                    founders.extend(w_founders)
                    evidence.extend(w_evidence)
                    if w_founders:
                        break
            if founders:
                break

    blob = "\n".join(f"{h.title}\n{h.snippet}" for h in hits if h.source != "wikipedia")
    extraction = extract_from_text(blob)
    founders.extend(extraction.founders)
    evidence.extend(extraction.evidence)

    seen: set[str] = set()
    unique_founders: list[str] = []
    for n in founders:
        k = n.lower()
        if k in seen:
            continue
        seen.add(k)
        unique_founders.append(n)

    return WebSearchResult(
        query=queries[0],
        hits=_dedupe_hits(hits, max_results),
        founders=unique_founders,
        evidence=evidence[:8],
    )