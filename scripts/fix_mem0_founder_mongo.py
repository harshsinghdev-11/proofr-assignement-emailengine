#!/usr/bin/env python3
"""Ensure single Mem0 founder in founders collection with published email."""

from __future__ import annotations

import sys
from pathlib import Path

PROOFR = Path(__file__).resolve().parents[2] / "proofr" / "proofr-backend"
sys.path.insert(0, str(PROOFR))

from dotenv import load_dotenv

load_dotenv(PROOFR / ".env")
load_dotenv(Path.home() / "Desktop" / "founder-finder" / ".env")

from proofr.mongo_store import get_database, utc_now_iso

EVIDENCE = [
    "https://www.ycombinator.com/companies/mem0: taranjeet@mem0.ai (YC company page scrape)"
]
CANONICAL_ID = "mem0-ai-taranjeet-singh"
LEGACY_ID = "fnd_taranjeet-singh"


def main() -> None:
    db = get_database()
    email_block = {
        "address": "taranjeet@mem0.ai",
        "label": "published",
        "evidence": EVIDENCE,
    }
    now = utc_now_iso()

    db["founders"].update_one(
        {"founderId": CANONICAL_ID},
        {
            "$set": {
                "fullName": "Taranjeet Singh",
                "companyName": "Mem0",
                "domain": "mem0.ai",
                "sector": "technology",
                "role": "Founder",
                "sourceUrl": "https://www.ycombinator.com/companies/mem0",
                "email": email_block,
                "updatedAt": now,
            },
            "$setOnInsert": {"createdAt": now},
        },
        upsert=True,
    )

    legacy = db["founders"].find_one({"founderId": LEGACY_ID})
    if legacy:
        db["founders"].delete_one({"founderId": LEGACY_ID})
        print(f"Removed duplicate {LEGACY_ID} (was {legacy.get('email')})")

    doc = db["founders"].find_one(
        {"founderId": CANONICAL_ID},
        {"_id": 0, "founderId": 1, "fullName": 1, "domain": 1, "email": 1},
    )
    count = db["founders"].count_documents({"domain": "mem0.ai"})
    print(f"Upserted {CANONICAL_ID}")
    print(doc)
    print(f"founders with domain mem0.ai: {count}")


if __name__ == "__main__":
    main()