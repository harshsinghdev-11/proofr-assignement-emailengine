from __future__ import annotations

from dataclasses import dataclass, field

from founder_finder.emails import PublishedEmail


@dataclass
class TextExcerpt:
    url: str
    text: str
    source: str = "site"


@dataclass
class GitLogHint:
    email: str
    author: str
    source_url: str


@dataclass
class KnowledgeBundle:
    domain: str = ""
    company_name: str = ""
    url: str = ""
    published: list[PublishedEmail] = field(default_factory=list)
    excerpts: list[TextExcerpt] = field(default_factory=list)
    git_hints: list[GitLogHint] = field(default_factory=list)
    sources_used: list[str] = field(default_factory=list)
    mx: dict = field(default_factory=dict)
    yc: dict = field(default_factory=dict)
    loops_run: int = 0

    def add_source(self, name: str) -> None:
        if name not in self.sources_used:
            self.sources_used.append(name)

    def merge_published(self, batch: list[PublishedEmail]) -> None:
        seen = {p.email for p in self.published}
        for pe in batch:
            if pe.email in seen:
                continue
            seen.add(pe.email)
            self.published.append(pe)

    def add_excerpt(self, url: str, text: str, source: str, *, max_len: int = 2500) -> None:
        chunk = text.strip()
        if not chunk:
            return
        self.excerpts.append(TextExcerpt(url=url, text=chunk[:max_len], source=source))

    def excerpt_blob(self, max_total: int = 10000) -> str:
        parts: list[str] = []
        total = 0
        for ex in self.excerpts:
            block = f"--- source: {ex.url} ({ex.source}) ---\n{ex.text}\n"
            if total + len(block) > max_total:
                break
            parts.append(block)
            total += len(block)
        return "\n".join(parts)