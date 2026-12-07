#!/usr/bin/env python3
"""Batch run looped founder-email pipeline from founder_seeds CSV."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from founder_finder.orchestrator import lookup_founder_email
from founder_finder.seeds import load_founder_seeds


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "-f",
        "--file",
        type=Path,
        default=ROOT / "data" / "founder_seeds.csv",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=ROOT / "data" / "founder_loop_export.json",
    )
    parser.add_argument("--max-loop", type=int, default=3, choices=[0, 1, 2, 3])
    parser.add_argument("--verify-all-candidates", action="store_true")
    parser.add_argument("--no-llm-suggest", action="store_true")
    parser.add_argument("--llm-rich-only", action="store_true")
    parser.add_argument("--no-search", action="store_true")
    parser.add_argument("--no-yc", action="store_true")
    args = parser.parse_args()

    seeds = load_founder_seeds(args.file)
    if not seeds:
        raise SystemExit(f"No seeds loaded from {args.file}")

    results = []
    for i, seed in enumerate(seeds, 1):
        print(f"[{i}/{len(seeds)}] {seed.founder_name} @ {seed.url}")
        row = lookup_founder_email(
            seed,
            max_loop=args.max_loop,
            use_search=not args.no_search,
            use_press=not args.no_search,
            use_yc=not args.no_yc,
            use_llm_suggest=not args.no_llm_suggest,
            llm_pass_rich_only=args.llm_rich_only,
            verify_candidates=args.verify_all_candidates,
        ).to_dict()
        results.append(row)
        src = row.get("email_source") or "none"
        print(
            f"    loops={row.get('knowledge_loops_run')} "
            f"published={row.get('founder_email')} "
            f"verified={row.get('founder_email_verified')} "
            f"source={src}"
        )

    args.output.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"Wrote {len(results)} rows -> {args.output}")


if __name__ == "__main__":
    main()