from __future__ import annotations

import re

from dataclasses import asdict, dataclass, field
from founder_finder.attribution import pick_emails_for_founders, pick_founder_email
from founder_finder.emails import PublishedEmail, extract_emails_from_html
from founder_finder.extract_llm import attribute_emails_with_llm
from founder_finder.extract_rules import extract_from_text
from founder_finder.press import search_press_emails
from founder_finder.scraper import ScrapeResult, fetch_site
from founder_finder.mx import mx_lookup
from founder_finder.pattern import pattern_from_published
from founder_finder.search_web import search_founders
from founder_finder.verify import verify_emails
from founder_finder.yc import lookup_yc


@dataclass
class FounderRecord:
    name: str
    email: str | None = None
    email_confidence: str = "none"
    email_evidence: list[str] = field(default_factory=list)


@dataclass
class CompanyEmailResult:
    url: str
    company_name: str
    domain: str
    founder_name: str | None = None
    founder_email: str | None = None
    email_confidence: str = "none"
    email_evidence: list[str] = field(default_factory=list)
    founders: list[dict] = field(default_factory=list)
    fallback_contacts: list[dict] = field(default_factory=list)
    yc: dict = field(default_factory=dict)
    personal_risk_emails: list[dict] = field(default_factory=list)
    manual_next_steps: list[str] = field(default_factory=list)
    compliance: list[str] = field(default_factory=list)
    sources_scraped: list[str] = field(default_factory=list)
    email_pattern: dict = field(default_factory=dict)
    inferred_candidates: list[dict] = field(default_factory=list)
    mx: dict = field(default_factory=dict)
    smtp_verification: dict = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def _merge_names(*lists: list[str]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for lst in lists:
        for n in lst:
            k = n.lower()
            if k in seen:
                continue
            seen.add(k)
            out.append(n)
    return out


def _collect_site_emails(scrape: ScrapeResult, domain: str) -> list[PublishedEmail]:
    all_emails: list[PublishedEmail] = []
    seen: set[str] = set()
    for p in scrape.pages:
        if p.error:
            continue
        batch = extract_emails_from_html(p.html or "", p.url, domain, text=p.text)
        for e in batch:
            if e.email in seen:
                continue
            seen.add(e.email)
            all_emails.append(e)
    return all_emails


def _fallback_contacts(emails: list[PublishedEmail]) -> list[dict]:
    out: list[dict] = []
    for pe in emails:
        if pe.on_domain and pe.is_generic and not pe.personal_risk:
            out.append({"email": pe.email, "type": "generic", "source_url": pe.source_url})
    seen: set[str] = set()
    uniq: list[dict] = []
    for item in out:
        if item["email"] in seen:
            continue
        seen.add(item["email"])
        uniq.append(item)
    return uniq


def _manual_steps(domain: str, founder_name: str | None, company_name: str) -> list[str]:
    steps = [
        f"Google dork: site:{domain} \"@{domain}\"",
        f'Google dork: site:linkedin.com/in "{company_name}" founder',
        f"MCA / Zauba / Tofler: search legal name for {company_name}",
        "LinkedIn: open founder profile → Contact info (manual)",
        "Wayback Machine: old /contact page on " + domain,
    ]
    if founder_name:
        steps.insert(
            1,
            f'Google dork: "{founder_name}" "@{domain}"',
        )
    return steps


def lookup_company(
    url: str,
    *,
    use_search: bool = True,
    use_press: bool = True,
    use_yc: bool = True,
    use_llm: bool = True,
    verify_smtp: bool = False,
    founders_override: list[str] | None = None,
) -> CompanyEmailResult:
    result = CompanyEmailResult(url=url, company_name="", domain="")
    result.compliance = [
        "business_address_only",
        "published_email_only_in_founder_email",
        "verify_before_outreach_dpdp",
    ]

    try:
        scrape = fetch_site(url)
    except ValueError as e:
        result.errors.append(str(e))
        return result

    result.company_name = scrape.company_name
    host = scrape.base_url.replace("https://", "").replace("http://", "").split("/")[0]
    if host.lower().startswith("www."):
        host = host[4:]
    result.domain = host
    result.sources_scraped = [p.url for p in scrape.pages if not p.error]

    for p in scrape.pages:
        if p.error:
            result.errors.append(f"{p.url}: {p.error}")

    founders = _merge_names(
        list(founders_override or []),
        scrape.json_ld_founders,
        extract_from_text(scrape.combined_text).founders,
    )

    published: list[PublishedEmail] = _collect_site_emails(scrape, result.domain)

    if use_yc:
        try:
            yc = lookup_yc(result.domain, result.company_name)
            if yc.matched:
                result.yc = {
                    "matched": True,
                    "url": yc.url,
                    "batch": yc.batch,
                    "name": yc.name,
                    "slug": yc.slug,
                    "source": yc.source,
                }
                founders = _merge_names(yc.founders, founders)
                for pe in yc.published_emails:
                    if isinstance(pe, PublishedEmail):
                        published.append(pe)
            else:
                result.yc = {"matched": False}
        except Exception as e:
            result.errors.append(f"yc: {e}")
            result.yc = {"matched": False}

    if use_search:
        try:
            search_res = search_founders(result.company_name, result.domain)
            founders = _merge_names(founders, search_res.founders)
            for h in search_res.hits:
                from founder_finder.emails import extract_emails_from_text

                for pe in extract_emails_from_text(h.snippet, h.url, result.domain):
                    pe.snippet = h.snippet[:300]
                    published.append(pe)
        except Exception as e:
            result.errors.append(f"search: {e}")

    if use_press and use_search:
        try:
            press_emails, _ = search_press_emails(result.company_name, result.domain)
            published.extend(press_emails)
        except Exception as e:
            result.errors.append(f"press: {e}")

    # dedupe published
    seen_e: set[str] = set()
    unique_pub: list[PublishedEmail] = []
    for pe in published:
        if pe.email in seen_e:
            continue
        seen_e.add(pe.email)
        unique_pub.append(pe)
    published = unique_pub

    for pe in published:
        if pe.personal_risk:
            result.personal_risk_emails.append(
                {"email": pe.email, "source_url": pe.source_url, "note": "freemail — not used for founder_email"}
            )

    if use_llm and not founders and not founders_override:
        from founder_finder.extract_llm import extract_with_llm

        search_blob = ""
        llm_f = extract_with_llm(
            result.company_name,
            result.domain,
            scrape.combined_text,
            search_blob,
        )
        if llm_f and llm_f.founders:
            founders = _merge_names(founders, llm_f.founders)

    # Drop nav/noise labels; prefer first two-word person names
    clean_founders: list[str] = []
    for n in founders:
        if not re.match(r"^[A-Z][\w'.-]+\s+[A-Z][\w'.-]+", n):
            continue
        if len(n.split()) > 4:
            continue
        clean_founders.append(n)
    if clean_founders:
        founders = clean_founders

    primary_founder = founders[0] if founders else None

    attributed = pick_emails_for_founders(founders, published)

    if use_llm and founders:
        llm_attr = attribute_emails_with_llm(
            result.company_name,
            founders,
            published,
        )
        if llm_attr:
            for name, (email, ev) in llm_attr.items():
                if email and name in attributed:
                    attributed[name] = (email, ev)

    founder_records: list[FounderRecord] = []
    primary_email: str | None = None
    primary_evidence: list[str] = []

    for name in founders:
        email, ev = attributed.get(name, (None, []))
        conf = "published" if email else "none"
        founder_records.append(
            FounderRecord(
                name=name,
                email=email,
                email_confidence=conf,
                email_evidence=ev,
            )
        )
        if primary_founder == name and email:
            primary_email = email
            primary_evidence = ev

    if not primary_email and primary_founder:
        email, ev = pick_founder_email(primary_founder, published)
        if email:
            primary_email = email
            primary_evidence = ev

    result.founder_name = primary_founder
    result.founder_email = primary_email
    result.email_confidence = "published" if primary_email else "none"
    result.email_evidence = primary_evidence
    result.founders = [
        {
            "name": fr.name,
            "email": fr.email,
            "email_confidence": fr.email_confidence,
            "email_evidence": fr.email_evidence,
        }
        for fr in founder_records
    ]
    result.fallback_contacts = _fallback_contacts(published)

    if not primary_email:
        result.manual_next_steps = _manual_steps(result.domain, primary_founder, result.company_name)

    try:
        pat, candidates = pattern_from_published(published, primary_founder, result.domain)
        result.email_pattern = {
            "pattern": pat.pattern,
            "confidence": pat.confidence,
            "sample_emails": pat.sample_emails,
        }
        result.inferred_candidates = [
            {"email": c.email, "rank": c.rank, "verified": c.verified, "note": c.note}
            for c in candidates
        ]
    except Exception as e:
        result.errors.append(f"pattern: {e}")

    try:
        result.mx = mx_lookup(result.domain)
    except Exception as e:
        result.mx = {"ok": False, "error": str(e)}

    if result.inferred_candidates:
        result.compliance.append("inferred_candidates_are_not_published_verify_manually")

    if verify_smtp and not primary_email and result.mx.get("ok"):
        candidates_to_probe = [c["email"] for c in result.inferred_candidates[:2]]
        if candidates_to_probe:
            try:
                vreport = verify_emails(
                    result.domain,
                    candidates_to_probe,
                    mx_hosts=result.mx.get("hosts") or [],
                )
                result.smtp_verification = vreport.to_dict()
                if vreport.accept_all:
                    result.compliance.append("accept_all_domain_inferred_untrusted")
                    for c in result.inferred_candidates:
                        c["note"] = (c.get("note") or "") + " accept-all domain"
            except Exception as e:
                result.errors.append(f"verify: {e}")
    elif verify_smtp and primary_email:
        result.smtp_verification = {
            "enabled": False,
            "warning": "Skipped probes: published founder_email present (published wins).",
        }
    elif verify_smtp:
        result.smtp_verification = {
            "enabled": False,
            "warning": "Skipped: no MX or no inferred candidates to probe (max 2).",
        }

    return result


# Backwards compatibility
lookup_founder = lookup_company