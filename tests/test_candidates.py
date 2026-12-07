from founder_finder.candidates import build_candidate_emails
from founder_finder.emails import PublishedEmail


def test_build_candidates_pattern_only():
    published = [
        PublishedEmail(
            email="hello@acme.com",
            source_url="https://acme.com",
            snippet="contact hello",
            on_domain=True,
            is_generic=True,
            personal_risk=False,
        )
    ]
    cands, pat = build_candidate_emails("Jane Doe", "acme.com", published, llm_suggestions=[])
    emails = {c["email"] for c in cands}
    assert "jane.doe@acme.com" in emails or "jane@acme.com" in emails
    assert pat.get("pattern")


def test_llm_suggestion_merged():
    published = []
    llm = [{"email": "unique.llm.only@mem0.ai", "confidence": "low", "reason": "test", "llm_pass": "light"}]
    cands, _ = build_candidate_emails("John Smith", "mem0.ai", published, llm_suggestions=llm)
    assert any(c["email"] == "unique.llm.only@mem0.ai" and c["origin"] == "llm_suggest" for c in cands)