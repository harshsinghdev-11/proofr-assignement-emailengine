from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

from rich.console import Console
from rich.table import Table

from founder_finder.orchestrator import lookup_founder_email
from founder_finder.pipeline import lookup_company
from founder_finder.seeds import FounderSeed, load_founder_seeds

console = Console()


def _load_urls_from_file(path: Path) -> list[str]:
    text = path.read_text(encoding="utf-8")
    if path.suffix.lower() == ".csv":
        urls: list[str] = []
        with path.open(encoding="utf-8", newline="") as f:
            reader = csv.DictReader(f)
            if reader.fieldnames:
                col = None
                for name in reader.fieldnames:
                    if name and name.lower() in ("url", "website", "domain", "company_url"):
                        col = name
                        break
                if col:
                    for row in reader:
                        u = (row.get(col) or "").strip()
                        if u:
                            urls.append(u)
                    return urls
        f = path.open(encoding="utf-8", newline="")
        reader = csv.reader(f)
        for row in reader:
            if row and row[0].strip().startswith("http"):
                urls.append(row[0].strip())
        return urls

    return [line.strip() for line in text.splitlines() if line.strip() and not line.startswith("#")]


def _write_csv(path: Path, rows: list[dict]) -> None:
    fields = [
        "url",
        "company_name",
        "founder_name",
        "founder_email",
        "email_confidence",
    ]
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(
                {
                    "url": r.get("url"),
                    "company_name": r.get("company_name"),
                    "founder_name": r.get("founder_name"),
                    "founder_email": r.get("founder_email"),
                    "email_confidence": r.get("email_confidence"),
                }
            )


def _print_human(rows: list[dict]) -> None:
    table = Table(title="Founder email (published only)")
    table.add_column("Company")
    table.add_column("Founder")
    table.add_column("Email")
    table.add_column("Confidence")

    for r in rows:
        table.add_row(
            (r.get("company_name") or r.get("domain") or "?")[:40],
            (r.get("founder_name") or "—")[:30],
            r.get("founder_email") or "—",
            r.get("email_confidence") or "none",
        )
    console.print(table)

    for r in rows:
        if r.get("email_evidence"):
            console.print(f"\n[bold]{r.get('company_name')}[/bold]")
            for e in r["email_evidence"][:3]:
                console.print(f"  • {e[:260]}")
        if r.get("fallback_contacts"):
            console.print("  Fallback:", ", ".join(c["email"] for c in r["fallback_contacts"][:3]))
        if r.get("inferred_candidates") and not r.get("founder_email"):
            top = r["inferred_candidates"][0]
            console.print(f"  [dim]Inferred (unverified):[/dim] {top.get('email')}")
        sv = r.get("smtp_verification") or {}
        if sv.get("enabled"):
            console.print(f"  SMTP verify ({sv.get('tool')}): accept_all={sv.get('accept_all')}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Find founder business email from company URL (published sources only).",
    )
    parser.add_argument("url", nargs="?", help="Company website URL")
    parser.add_argument("-f", "--file", type=Path, help="Text/CSV file with URLs")
    parser.add_argument("--json", action="store_true", help="Print JSON")
    parser.add_argument("--csv-out", type=Path, help="Write batch summary CSV")
    parser.add_argument("--no-search", action="store_true", help="Skip web/press search")
    parser.add_argument("--no-yc", action="store_true", help="Skip Y Combinator index")
    parser.add_argument("--no-llm", action="store_true", help="Skip Ollama")
    parser.add_argument(
        "--verify",
        action="store_true",
        help="SMTP verify up to 2 inferred emails (legacy lookup_company mode)",
    )
    parser.add_argument(
        "--seeds-csv",
        type=Path,
        help="CSV with url, founder_name, optional github_org — uses looped pipeline",
    )
    parser.add_argument(
        "--founder-name",
        action="append",
        default=[],
        help="Founder name for looped mode (with URL or --file of urls)",
    )
    parser.add_argument("--max-loop", type=int, default=3, choices=[0, 1, 2, 3])
    parser.add_argument(
        "--verify-all-candidates",
        action="store_true",
        help="Reacher-verify candidate emails (looped pipeline)",
    )
    parser.add_argument("--no-llm-suggest", action="store_true")
    parser.add_argument(
        "--llm-rich-only",
        action="store_true",
        help="Skip light LLM pass; rich pass only after loop 3",
    )
    parser.add_argument("-o", "--output", type=Path, help="Write JSON results to file")
    args = parser.parse_args(argv)

    results: list[dict] = []

    if args.seeds_csv:
        seeds = load_founder_seeds(args.seeds_csv)
        if not seeds:
            parser.error("No valid rows in seeds CSV (need url + founder_name)")
        results = [
            lookup_founder_email(
                s,
                max_loop=args.max_loop,
                use_yc=not args.no_yc,
                use_llm_suggest=not args.no_llm_suggest,
                use_llm_attribute=not args.no_llm,
                llm_pass_rich_only=args.llm_rich_only,
                verify_candidates=args.verify_all_candidates,
            ).to_dict()
            for s in seeds
        ]
    else:
        urls: list[str] = []
        if args.file:
            urls.extend(_load_urls_from_file(args.file))
        if args.url:
            urls.append(args.url)
        if not urls:
            parser.error("Provide a URL, --file, or --seeds-csv")

        if args.founder_name:
            for u in urls:
                for fn in args.founder_name:
                    seed = FounderSeed(url=u, founder_name=fn, loop_cap=args.max_loop)
                    results.append(
                        lookup_founder_email(
                            seed,
                            max_loop=args.max_loop,
                            use_search=not args.no_search,
                            use_press=not args.no_search,
                            use_yc=not args.no_yc,
                            use_llm_suggest=not args.no_llm_suggest,
                            use_llm_attribute=not args.no_llm,
                            llm_pass_rich_only=args.llm_rich_only,
                            verify_candidates=args.verify_all_candidates,
                        ).to_dict()
                    )
        else:
            use_search = not args.no_search
            results = [
                lookup_company(
                    u,
                    use_search=use_search,
                    use_press=use_search,
                    use_yc=not args.no_yc,
                    use_llm=not args.no_llm,
                    verify_smtp=args.verify,
                    founders_override=args.founder_name or None,
                ).to_dict()
                for u in urls
            ]

    if args.csv_out:
        _write_csv(args.csv_out, results)

    if args.output:
        args.output.write_text(
            json.dumps(results[0] if len(results) == 1 else results, indent=2),
            encoding="utf-8",
        )

    if args.json or args.output:
        if args.json:
            print(json.dumps(results[0] if len(results) == 1 else results, indent=2))
    elif not args.csv_out or len(results) == 1:
        _print_human(results)

    return 0


if __name__ == "__main__":
    sys.exit(main())