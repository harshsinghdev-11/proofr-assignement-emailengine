#!/usr/bin/env python3
"""Scan YC-index domains for published founder emails (site scrape only).

Deprecated for Proofr if you want India-only — use export_proofr_seed.py + proofr_seed_urls.txt instead.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from founder_finder.pipeline import lookup_company
from founder_finder.yc_index import load_yc_index


def main() -> None:
    limit = int(sys.argv[1]) if len(sys.argv) > 1 else 150
    step = int(sys.argv[2]) if len(sys.argv) > 2 else 3
    index = load_yc_index()
    hosts = list(index.keys())[::step][:limit]
    published_rows = []
    founder_count = 0

    for i, host in enumerate(hosts, 1):
        url = f"https://{host}"
        print(f"[{i}/{len(hosts)}] {host}", flush=True)
        try:
            r = lookup_company(url, use_yc=False, use_search=False, use_press=False, use_llm=False)
        except Exception as e:
            print(f"  skip: {e}", flush=True)
            continue
        d = r.to_dict()
        founders_with = [
            f for f in (d.get("founders") or []) if f.get("email_confidence") == "published" and f.get("email")
        ]
        if founders_with or (d.get("founder_email") and d.get("email_confidence") == "published"):
            published_rows.append(d)
            founder_count += len(founders_with) or 1
            print(f"  +{len(founders_with) or 1} published", flush=True)
        if founder_count >= 25:
            break

    out = ROOT / "data" / "proofr_yc_published_scan.json"
    out.write_text(json.dumps(published_rows, indent=2), encoding="utf-8")
    print(f"Done. companies={len(published_rows)} founder_emails~={founder_count} -> {out}")


if __name__ == "__main__":
    main()