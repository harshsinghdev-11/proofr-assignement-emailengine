#!/usr/bin/env python3
"""Run founder-finder on URL lists and write JSON for proofr import (published emails only).

Default list: data/proofr_seed_urls.txt (India startups only).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from founder_finder.pipeline import lookup_company


def load_urls(path: Path) -> list[str]:
    urls: list[str] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if not line.startswith("http"):
            line = "https://" + line
        urls.append(line)
    return urls


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "-f",
        "--file",
        type=Path,
        default=ROOT / "data" / "proofr_seed_urls.txt",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=ROOT / "data" / "proofr_export.json",
    )
    parser.add_argument("--no-search", action="store_true")
    parser.add_argument("--no-yc", action="store_true")
    args = parser.parse_args()

    urls = load_urls(args.file)
    results = []
    published_only = []

    for i, url in enumerate(urls, 1):
        print(f"[{i}/{len(urls)}] {url}")
        row = lookup_company(
            url,
            use_search=not args.no_search,
            use_press=not args.no_search,
            use_yc=not args.no_yc,
            use_llm=False,
        ).to_dict()
        results.append(row)
        if row.get("founder_email") and row.get("email_confidence") == "published":
            published_only.append(row)
        elif any(
            f.get("email") and f.get("email_confidence") == "published"
            for f in (row.get("founders") or [])
        ):
            published_only.append(row)

    args.output.write_text(json.dumps(results, indent=2), encoding="utf-8")
    pub_path = args.output.with_name(args.output.stem + "_published.json")
    pub_path.write_text(json.dumps(published_only, indent=2), encoding="utf-8")
    print(f"Wrote {len(results)} rows -> {args.output}")
    print(f"Published founder email rows: {len(published_only)} -> {pub_path}")


if __name__ == "__main__":
    main()