from __future__ import annotations

import json
import re
import time
from pathlib import Path
from urllib.parse import urlparse

import httpx

from founder_finder.scraper import USER_AGENT

YC_ALL_URL = "https://yc-oss.github.io/api/companies/all.json"
CACHE_TTL_SEC = 7 * 24 * 3600


def _cache_path() -> Path:
    base = Path.home() / ".founder-finder"
    base.mkdir(parents=True, exist_ok=True)
    return base / "yc_companies_all.json"


def _website_host(url: str | None) -> str | None:
    if not url or not str(url).strip():
        return None
    raw = str(url).strip()
    if not raw.startswith("http"):
        raw = "https://" + raw
    try:
        host = urlparse(raw).netloc.lower().removeprefix("www.")
        return host or None
    except Exception:
        return None


def load_yc_index(force_refresh: bool = False) -> dict[str, dict]:
    """Map registrable website host -> YC company record from OSS mirror."""
    path = _cache_path()
    if not force_refresh and path.is_file():
        age = time.time() - path.stat().st_mtime
        if age < CACHE_TTL_SEC:
            try:
                return json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                pass

    with httpx.Client(timeout=120.0, headers={"User-Agent": USER_AGENT}) as client:
        resp = client.get(YC_ALL_URL)
        resp.raise_for_status()
        companies = resp.json()

    by_host: dict[str, dict] = {}
    for co in companies:
        if not isinstance(co, dict):
            continue
        host = _website_host(co.get("website"))
        if not host:
            continue
        if host in by_host:
            continue
        slug = co.get("slug") or ""
        by_host[host] = {
            "name": co.get("name"),
            "slug": slug,
            "batch": co.get("batch"),
            "yc_url": co.get("url")
            or (f"https://www.ycombinator.com/companies/{slug}" if slug else None),
            "one_liner": co.get("one_liner"),
        }

    path.write_text(json.dumps(by_host), encoding="utf-8")
    return by_host


def lookup_yc_by_domain(domain: str) -> dict | None:
    host = domain.lower().split("/")[0].removeprefix("www.")
    index = load_yc_index()
    if host in index:
        return index[host]
    # suffix match for subdomains
    for key, rec in index.items():
        if host == key or host.endswith("." + key):
            return rec
    return None


PERSON_LINK_RE = re.compile(r"^[A-Z][\w'.-]+\s+[A-Z][\w'.-]+(?:\s+[A-Z][\w'.-]+)?$")


def founders_from_yc_html(html: str) -> list[str]:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "lxml")
    names: list[str] = []
    seen: set[str] = set()

    for a in soup.find_all("a", href=True):
        href = a["href"]
        if "/founders/" not in href:
            continue
        label = a.get_text(strip=True)
        if not label or len(label) > 48:
            continue
        if not PERSON_LINK_RE.match(label):
            continue
        key = label.lower()
        if key in seen:
            continue
        seen.add(key)
        names.append(label)

    if not names:
        from founder_finder.extract_rules import extract_from_text

        names = extract_from_text(soup.get_text("\n", strip=True)).founders

    return names