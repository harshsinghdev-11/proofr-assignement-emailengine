from __future__ import annotations

import re
from urllib.parse import urljoin, urlparse

import httpx

from founder_finder.emails import PublishedEmail, extract_emails_from_text
from founder_finder.knowledge import KnowledgeBundle
from founder_finder.scraper import USER_AGENT

MAX_PDF_BYTES = 5_000_000


def _extract_pdf_text(data: bytes) -> str:
    try:
        import fitz  # pymupdf
    except ImportError:
        return ""
    try:
        doc = fitz.open(stream=data, filetype="pdf")
        parts: list[str] = []
        for page in doc:
            parts.append(page.get_text())
        return "\n".join(parts)
    except Exception:
        return ""


def enrich_from_pdfs(
    bundle: KnowledgeBundle,
    domain: str,
    founder_name: str,
    page_html_blobs: list[tuple[str, str]],
    *,
    max_pdfs: int = 3,
    client: httpx.Client | None = None,
) -> tuple[list[PublishedEmail], list[str]]:
    emails: list[PublishedEmail] = []
    errors: list[str] = []
    pdf_urls: list[str] = []
    for page_url, html in page_html_blobs:
        for m in re.finditer(r'href=["\']([^"\']+\.pdf[^"\']*)["\']', html, re.I):
            full = urljoin(page_url, m.group(1))
            host = urlparse(full).netloc.lower().removeprefix("www.")
            if host == domain or host.endswith("." + domain):
                pdf_urls.append(full.split("#")[0])

    seen: set[str] = set()
    owned = client is None
    if owned:
        client = httpx.Client(
            follow_redirects=True,
            timeout=30.0,
            headers={"User-Agent": USER_AGENT},
        )
    assert client is not None

    try:
        for pdf_url in pdf_urls:
            if len(seen) >= max_pdfs:
                break
            if pdf_url in seen:
                continue
            seen.add(pdf_url)
            try:
                resp = client.get(pdf_url)
                if resp.status_code >= 400:
                    continue
                data = resp.content
                if len(data) > MAX_PDF_BYTES:
                    continue
                ctype = resp.headers.get("content-type", "")
                if "pdf" not in ctype.lower() and not pdf_url.lower().endswith(".pdf"):
                    continue
                text = _extract_pdf_text(data)
                if not text:
                    errors.append("pdf:pymupdf_unavailable_or_parse_failed")
                    continue
                if founder_name.lower() in text.lower():
                    bundle.add_excerpt(pdf_url, text, "pdf")
                emails.extend(extract_emails_from_text(text, pdf_url, domain))
            except Exception as e:
                errors.append(f"pdf:{e}")
    finally:
        if owned:
            client.close()

    return emails, errors