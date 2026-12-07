from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field

from founder_finder.attribution import pick_emails_for_founders, pick_founder_email
from founder_finder.candidates import build_candidate_emails
from founder_finder.emails import PublishedEmail, extract_emails_from_html
from founder_finder.extract_llm import attribute_emails_with_llm
from founder_finder.knowledge import KnowledgeBundle
from founder_finder.llm_candidates import suggest_emails_with_llm
from founder_finder.mx import mx_lookup
from founder_finder.press import search_press_emails
from founder_finder.scraper import (
    discover_github_org_from_html,
    fetch_site,
    fetch_site_light,
)
from founder_finder.search_web import search_founders
from founder_finder.seeds import FounderSeed
from founder_finder.sources.blogs import enrich_from_blogs
from founder_finder.sources.conferences import enrich_from_conferences
from founder_finder.sources.github_git import harvest_github_git
from founder_finder.sources.pdfs import enrich_from_pdfs
from founder_finder.verify import pick_best_verified_email, verify_emails
from founder_finder.yc import lookup_yc


@dataclass
class FounderEmailLoopResult:
    url: str
    company_name: str
    domain: str
    founder_name_input: str
    founder_name: str | None = None
    founder_email: str | None = None
    email_confidence: str = "none"
    email_evidence: list[str] = field(default_factory=list)
    founder_email_verified: str | None = None
    email_source: str = "none"
    founders: list[dict] = field(default_factory=list)
    fallback_contacts: list[dict] = field(default_factory=list)
    yc: dict = field(default_factory=dict)
    personal_risk_emails: list[dict] = field(default_factory=list)
    compliance: list[str] = field(default_factory=list)
    sources_scraped: list[str] = field(default_factory=list)
    email_pattern: dict = field(default_factory=dict)
    inferred_candidates: list[dict] = field(default_factory=list)
    candidate_emails: list[dict] = field(default_factory=list)
    llm_suggestions: list[dict] = field(default_factory=list)
    mx: dict = field(default_factory=dict)
    smtp_verification: dict = field(default_factory=dict)
    knowledge_loops_run: int = 0
    sources_used: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def _collect_from_scrape(scrape, domain: str, bundle: KnowledgeBundle) -> None:
    for p in scrape.pages:
        if p.error:
            continue
        bundle.add_excerpt(p.url, p.text, "site")
        batch = extract_emails_from_html(p.html or "", p.url, domain, text=p.text)
        bundle.merge_published(batch)


def _fallback_contacts(emails: list[PublishedEmail]) -> list[dict]:
    out: list[dict] = []
    seen: set[str] = set()
    for pe in emails:
        if pe.on_domain and pe.is_generic and not pe.personal_risk:
            if pe.email in seen:
                continue
            seen.add(pe.email)
            out.append({"email": pe.email, "type": "generic", "source_url": pe.source_url})
    return out


def lookup_founder_email(
    seed: FounderSeed,
    *,
    max_loop: int | None = None,
    use_search: bool = True,
    use_press: bool = True,
    use_yc: bool = True,
    use_llm_attribute: bool = True,
    use_llm_suggest: bool = True,
    llm_pass_rich_only: bool = False,
    verify_candidates: bool = False,
    max_probes: int = 12,
    probe_delay_seconds: float = 0.5,
    stop_on_published: bool = True,
) -> FounderEmailLoopResult:
    cap = seed.loop_cap if max_loop is None else max(0, min(3, max_loop))
    founder = seed.founder_name.strip()
    result = FounderEmailLoopResult(
        url=seed.url,
        company_name=seed.company_name or "",
        domain="",
        founder_name_input=founder,
        founder_name=founder or None,
        compliance=[
            "business_address_only",
            "published_email_only_in_founder_email",
            "llm_suggestions_are_not_published",
            "verify_before_outreach_dpdp",
        ],
    )
    bundle = KnowledgeBundle(url=seed.url)
    page_html_blobs: list[tuple[str, str]] = []

    # Loop 0
    try:
        host = seed.url.replace("https://", "").replace("http://", "").split("/")[0]
        if host.lower().startswith("www."):
            host = host[4:]
        bundle.domain = host
        result.domain = host
        bundle.mx = mx_lookup(host)
        result.mx = bundle.mx
        bundle.add_source("mx")
        bundle.loops_run = 0
    except Exception as e:
        result.errors.append(f"loop0:{e}")
    bundle.loops_run = 0

    if cap < 1:
        result.knowledge_loops_run = 0
        return _finalize(
            result,
            bundle,
            founder,
            None,
            [],
            use_llm_attribute,
            use_llm_suggest,
            llm_pass_rich_only,
            verify_candidates,
            max_probes,
            probe_delay_seconds,
        )

    published_email: str | None = None
    published_evidence: list[str] = []

    def check_published() -> bool:
        nonlocal published_email, published_evidence
        if not founder:
            return False
        email, ev = pick_founder_email(founder, bundle.published)
        if email:
            published_email = email
            published_evidence = ev
            return True
        return False

    # Loop 1
    if cap >= 1:
        bundle.loops_run = 1
        try:
            light = fetch_site_light(seed.url)
            result.company_name = seed.company_name or light.company_name
            bundle.company_name = result.company_name
            _collect_from_scrape(light, result.domain, bundle)
            bundle.add_source("site_light")
            result.sources_scraped.extend(p.url for p in light.pages if not p.error)
            for p in light.pages:
                if p.html and not p.error:
                    page_html_blobs.append((p.url, p.html))
            if use_yc:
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
                    bundle.yc = result.yc
                    for pe in yc.published_emails:
                        if isinstance(pe, PublishedEmail):
                            bundle.merge_published([pe])
                    bundle.add_source("yc")
        except Exception as e:
            result.errors.append(f"loop1:{e}")

        if stop_on_published and check_published():
            result.knowledge_loops_run = 1
            return _finalize(
                result,
                bundle,
                founder,
                published_email,
                published_evidence,
                use_llm_attribute,
                False,
                llm_pass_rich_only,
                False,
                max_probes,
                probe_delay_seconds,
            )

    # Loop 2
    if cap >= 2:
        bundle.loops_run = 2
        try:
            full = fetch_site(seed.url)
            if not result.company_name:
                result.company_name = full.company_name
                bundle.company_name = full.company_name
            _collect_from_scrape(full, result.domain, bundle)
            bundle.add_source("site_full")
            for p in full.pages:
                if not p.error and p.url not in result.sources_scraped:
                    result.sources_scraped.append(p.url)
                if p.html and not p.error:
                    page_html_blobs.append((p.url, p.html))

            if use_search:
                sr = search_founders(result.company_name, result.domain)
                bundle.add_source("web_search")
                for h in sr.hits:
                    from founder_finder.emails import extract_emails_from_text

                    bundle.add_excerpt(h.url, h.snippet, "web_search")
                    bundle.merge_published(
                        extract_emails_from_text(h.snippet, h.url, result.domain)
                    )

            if use_press and use_search:
                press_emails, press_hits = search_press_emails(
                    result.company_name, result.domain
                )
                bundle.merge_published(press_emails)
                bundle.add_source("press")
                for h in press_hits:
                    bundle.add_excerpt(h.url, h.snippet, "press")
        except Exception as e:
            result.errors.append(f"loop2:{e}")

        if stop_on_published and check_published():
            result.knowledge_loops_run = 2
            return _finalize(
                result,
                bundle,
                founder,
                published_email,
                published_evidence,
                use_llm_attribute,
                False,
                llm_pass_rich_only,
                False,
                max_probes,
                probe_delay_seconds,
            )

    # Loop 3
    if cap >= 3:
        bundle.loops_run = 3
        github_org = seed.github_org
        if not github_org:
            for _, html in page_html_blobs[:5]:
                github_org = discover_github_org_from_html(html)
                if github_org:
                    break

        try:
            blog_emails, err_b = enrich_from_blogs(
                bundle, seed.url, result.domain, founder
            )
            bundle.merge_published(blog_emails)
            if blog_emails:
                bundle.add_source("blog")
            result.errors.extend(err_b)

            pdf_emails, err_p = enrich_from_pdfs(
                bundle, result.domain, founder, page_html_blobs
            )
            bundle.merge_published(pdf_emails)
            if pdf_emails:
                bundle.add_source("pdf")
            result.errors.extend(err_p)

            conf_emails, err_c = enrich_from_conferences(
                bundle, result.company_name, result.domain, founder
            )
            bundle.merge_published(conf_emails)
            if conf_emails:
                bundle.add_source("conference")
            result.errors.extend(err_c)

            if github_org:
                git_emails, err_g = harvest_github_git(
                    bundle, result.domain, founder, github_org
                )
                bundle.merge_published(git_emails)
                bundle.add_source("git_log")
                result.errors.extend(err_g)
        except Exception as e:
            result.errors.append(f"loop3:{e}")

        check_published()

    result.knowledge_loops_run = bundle.loops_run
    return _finalize(
        result,
        bundle,
        founder,
        published_email,
        published_evidence,
        use_llm_attribute,
        use_llm_suggest,
        llm_pass_rich_only,
        verify_candidates,
        max_probes,
        probe_delay_seconds,
        llm_light=cap >= 2,
        llm_rich=cap >= 3,
    )


def _finalize(
    result: FounderEmailLoopResult,
    bundle: KnowledgeBundle,
    founder: str,
    published_email: str | None,
    published_evidence: list[str],
    use_llm_attribute: bool,
    use_llm_suggest: bool,
    llm_pass_rich_only: bool,
    verify_candidates: bool,
    max_probes: int,
    probe_delay_seconds: float,
    *,
    llm_light: bool = False,
    llm_rich: bool = False,
) -> FounderEmailLoopResult:
    result.sources_used = list(bundle.sources_used)
    result.knowledge_loops_run = bundle.loops_run

    for pe in bundle.published:
        if pe.personal_risk:
            result.personal_risk_emails.append(
                {"email": pe.email, "source_url": pe.source_url, "note": "freemail"}
            )

    founders = [founder] if founder else []
    attributed = pick_emails_for_founders(founders, bundle.published)
    if use_llm_attribute and founders:
        llm_attr = attribute_emails_with_llm(
            result.company_name, founders, bundle.published
        )
        if llm_attr:
            for name, (email, ev) in llm_attr.items():
                if email and name in attributed:
                    attributed[name] = (email, ev)

    if not published_email and founder:
        email, ev = attributed.get(founder, (None, []))
        if not email:
            email, ev = pick_founder_email(founder, bundle.published)
        if email:
            published_email = email
            published_evidence = ev

    all_llm: list[dict] = []
    pattern_doc: dict = {}

    if published_email:
        use_llm_suggest = False
        verify_candidates = False

    if founder:
        if use_llm_suggest and llm_light and not llm_pass_rich_only:
            _, pattern_doc = build_candidate_emails(founder, result.domain, bundle.published)
            light = suggest_emails_with_llm(
                founder,
                result.domain,
                result.company_name,
                bundle,
                pattern_doc,
                pass_kind="light",
            )
            if light.used:
                all_llm.extend(light.suggestions)
            elif light.warning:
                result.errors.append(f"llm_light:{light.warning}")

        if use_llm_suggest and llm_rich:
            if not pattern_doc:
                _, pattern_doc = build_candidate_emails(founder, result.domain, bundle.published)
            rich = suggest_emails_with_llm(
                founder,
                result.domain,
                result.company_name,
                bundle,
                pattern_doc,
                pass_kind="rich",
            )
            if rich.used:
                all_llm.extend(rich.suggestions)
            elif rich.warning:
                result.errors.append(f"llm_rich:{rich.warning}")

        candidates, pattern_doc = build_candidate_emails(
            founder,
            result.domain,
            bundle.published,
            llm_suggestions=all_llm,
        )
        result.candidate_emails = candidates
        result.email_pattern = pattern_doc
        result.inferred_candidates = [
            {
                "email": c["email"],
                "rank": c["rank"],
                "verified": False,
                "note": f"{c.get('origin')}: {c.get('note', '')}".strip(),
            }
            for c in candidates
            if c.get("origin") not in ("published",)
        ]
        result.llm_suggestions = all_llm

    result.founder_name = founder or result.founder_name
    result.founder_email = published_email
    result.email_confidence = "published" if published_email else "none"
    result.email_evidence = published_evidence
    result.email_source = "published" if published_email else "none"

    for name in founders:
        em, ev = attributed.get(name, (None, []))
        if not em and name == founder:
            em, ev = published_email, published_evidence
        result.founders.append(
            {
                "name": name,
                "email": em,
                "email_confidence": "published" if em else "none",
                "email_evidence": ev,
            }
        )

    result.fallback_contacts = _fallback_contacts(bundle.published)

    if verify_candidates and not published_email and result.candidate_emails:
        probe_list = [
            c["email"]
            for c in result.candidate_emails
            if c.get("origin") != "published"
        ]
        try:
            vreport = verify_emails(
                result.domain,
                probe_list,
                mx_hosts=result.mx.get("hosts") or [],
                max_checks=max_probes,
                probe_delay_seconds=probe_delay_seconds,
            )
            result.smtp_verification = vreport.to_dict()
            best = pick_best_verified_email(vreport)
            if best:
                result.founder_email_verified = best
                result.email_source = "smtp_probe"
                result.compliance.append("smtp_probe_not_published")
            if vreport.accept_all:
                result.compliance.append("accept_all_domain_inferred_untrusted")
        except Exception as e:
            result.errors.append(f"verify:{e}")

    return result