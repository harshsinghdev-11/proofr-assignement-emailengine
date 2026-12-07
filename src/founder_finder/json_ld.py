from __future__ import annotations

import json
import re
from typing import Any, Iterator

from bs4 import BeautifulSoup

FOUNDER_TITLE_RE = re.compile(r"\bco-?founder\b|\bfounder\b", re.I)


def _iter_nodes(data: Any) -> Iterator[dict[str, Any]]:
    if isinstance(data, list):
        for item in data:
            yield from _iter_nodes(item)
    elif isinstance(data, dict):
        yield data
        graph = data.get("@graph")
        if isinstance(graph, list):
            yield from _iter_nodes(graph)


def _type_names(obj: dict[str, Any]) -> set[str]:
    raw = obj.get("@type", "")
    if isinstance(raw, list):
        return {str(t).lower() for t in raw}
    return {str(raw).lower()} if raw else set()


def _person_name(obj: dict[str, Any]) -> str | None:
    if "name" not in obj:
        return None
    name = str(obj["name"]).strip()
    if not name or len(name) > 80:
        return None
    return name


def _founder_from_person(obj: dict[str, Any]) -> str | None:
    types = _type_names(obj)
    if "person" not in types:
        return None
    title = obj.get("jobTitle") or obj.get("role") or ""
    if isinstance(title, list):
        title = " ".join(str(t) for t in title)
    title_s = str(title)
    if not FOUNDER_TITLE_RE.search(title_s):
        return None
    return _person_name(obj)


def extract_founders_from_html(html: str) -> tuple[list[str], list[str]]:
    soup = BeautifulSoup(html, "lxml")
    founders: list[str] = []
    evidence: list[str] = []

    for script in soup.find_all("script", type="application/ld+json"):
        raw = script.string or script.get_text()
        if not raw or not raw.strip():
            continue
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            continue

        for node in _iter_nodes(data):
            types = _type_names(node)

            if "organization" in types or "corporation" in types or "localbusiness" in types:
                for key in ("founder", "founders"):
                    val = node.get(key)
                    if not val:
                        continue
                    items = val if isinstance(val, list) else [val]
                    for item in items:
                        if isinstance(item, dict):
                            name = _person_name(item) or _founder_from_person(item)
                        else:
                            name = str(item).strip()
                        if name:
                            founders.append(name)
                            evidence.append(f"JSON-LD Organization {key}: {name}")

            person = _founder_from_person(node)
            if person:
                founders.append(person)
                evidence.append(f"JSON-LD Person: {person}")

    seen: set[str] = set()
    unique: list[str] = []
    for f in founders:
        k = f.lower()
        if k in seen:
            continue
        seen.add(k)
        unique.append(f)

    return unique, evidence