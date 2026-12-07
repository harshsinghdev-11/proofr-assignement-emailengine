from __future__ import annotations

import csv
import json
from dataclasses import asdict, dataclass
from pathlib import Path


@dataclass
class FounderSeed:
    url: str
    founder_name: str
    github_org: str = ""
    company_name: str = ""
    loop_cap: int = 3

    def to_dict(self) -> dict:
        return asdict(self)


def load_founder_seeds(path: Path) -> list[FounderSeed]:
    if path.suffix.lower() == ".json":
        raw = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            raw = [raw]
        out: list[FounderSeed] = []
        for row in raw:
            out.append(_row_to_seed(row))
        return out

    seeds: list[FounderSeed] = []
    with path.open(encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames:
            return _load_urls_only(path)
        for row in reader:
            url = (row.get("url") or row.get("website") or "").strip()
            founder = (row.get("founder_name") or row.get("founder") or "").strip()
            if not url or not founder:
                continue
            cap = row.get("loop_cap") or row.get("max_loop") or "3"
            try:
                loop_cap = int(str(cap).strip())
            except ValueError:
                loop_cap = 3
            seeds.append(
                FounderSeed(
                    url=url if url.startswith("http") else f"https://{url}",
                    founder_name=founder,
                    github_org=(row.get("github_org") or row.get("github") or "").strip(),
                    company_name=(row.get("company_name") or row.get("company") or "").strip(),
                    loop_cap=max(0, min(3, loop_cap)),
                )
            )
    return seeds


def _load_urls_only(path: Path) -> list[FounderSeed]:
    seeds: list[FounderSeed] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if not line.startswith("http"):
            line = "https://" + line
        seeds.append(FounderSeed(url=line, founder_name="", loop_cap=3))
    return [s for s in seeds if s.founder_name]


def _row_to_seed(row: dict) -> FounderSeed:
    url = str(row.get("url") or "").strip()
    if url and not url.startswith("http"):
        url = "https://" + url
    cap = int(row.get("loop_cap", row.get("max_loop", 3)))
    return FounderSeed(
        url=url,
        founder_name=str(row.get("founder_name") or row.get("founder") or "").strip(),
        github_org=str(row.get("github_org") or row.get("github") or "").strip(),
        company_name=str(row.get("company_name") or row.get("company") or "").strip(),
        loop_cap=max(0, min(3, cap)),
    )