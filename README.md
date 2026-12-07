# founder-finder

Find **published founder business email** from a company website URL.

**Path:** `C:\Users\harsh\Desktop\founder-finder`

**Next agent:** read [`AGENT_HANDOFF.md`](AGENT_HANDOFF.md) for pending work, locked rules, and Proofr integration.

## Phases

| Phase | Status |
|-------|--------|
| **P1** | Published `founder_email` + evidence, fallbacks, manual steps |
| **P2** | YC domain index (~all companies) + founder names from YC page |
| **P3** | `email_pattern` + `inferred_candidates` (never in `founder_email`) + `mx` |
| **P4** | `--verify` SMTP checks (max 2) + `accept_all` flag |
| **P5** | Looped pipeline: name-first seeds, knowledge tiers, LLM email suggestions, bulk verify |

## Rules (locked)

- `founder_email` = **published only** (`email_confidence`: `published` | `none`).
- **Published wins** — pattern guesses live in `inferred_candidates` only.

## Setup

```powershell
cd $env:USERPROFILE\Desktop\founder-finder
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e .
ollama pull qwen2.5:3b   # optional
```

YC index caches to `%USERPROFILE%\.founder-finder\yc_companies_all.json` on first run (~11MB download).

**Proofr / India-only seeds:** use `data/proofr_seed_urls.txt` (Indian startups). Export for MongoDB:

```powershell
.\.venv\Scripts\python scripts\export_proofr_seed.py --no-search --no-yc
uv run python ..\proofr\proofr-backend\scripts\import_founders_from_json.py data\proofr_export_published.json
```

## Usage

```powershell
founder-finder https://stripe.com --json
founder-finder --file urls.csv --json --csv-out results.csv
founder-finder https://example.com --no-search
founder-finder https://example.com --no-yc
founder-finder https://stripe.com --no-search --verify --json

# Name-first looped pipeline (published → LLM candidates → optional Reacher on all candidates)
founder-finder --seeds-csv data\founder_seeds.example.csv --max-loop 3 --json -o data\founder_loop_export.json
founder-finder https://mem0.ai --founder-name "Taranjeet Singh" --max-loop 2 --no-llm-suggest --json
.\.venv\Scripts\python scripts\run_founder_email_loops.py -f data\founder_seeds.csv --max-loop 3

# PDF extraction in loop 3 (optional)
pip install -e ".[pdf]"
```

**Companies Mongo import** (published, then `smtp_probe`, else demo):

```powershell
uv run python ..\proofr\proofr-backend\scripts\import_companies_from_json.py data\founder_loop_export.json
```

| Flag | Meaning |
|------|---------|
| `--no-search` | No web/press search |
| `--no-yc` | Skip Y Combinator index |
| `--no-llm` | Skip Ollama |
| `--verify` | Probe up to **2** inferred emails (not published `founder_email`) |

### Reacher (Option A — recommended for `--verify`)

Official **Windows** binaries are not published; use the installer (downloads Linux CLI into **WSL** and adds `bin/check_if_email_exists.cmd`):

```powershell
cd $env:USERPROFILE\Desktop\founder-finder
.\scripts\install-reacher.ps1   # needs WSL + curl; puts binary in tools\reacher\
founder-finder https://stripe.com --no-search --verify --json
```

Auto-detects `bin\check_if_email_exists.cmd` (calls Reacher inside WSL). Each `--verify` run may take **1–2 minutes** (SMTP checks). Max **2 probes** per company.

Fallback (less reliable): `$env:FOUNDER_FINDER_SMTP_PROBE = "1"`

## Key JSON fields

- `founder_email`, `email_evidence`, `founders[]`
- `yc` — `{ matched, url, batch, name, slug }`
- `email_pattern` — `{ pattern, confidence, sample_emails }`
- `inferred_candidates` — ranked guesses when no published founder email
- `mx` — `{ ok, hosts }`
- `smtp_verification` — `{ accept_all, checks, tool, warning }` when `--verify`

## Compliance

Business addresses only; verify before outreach; DPDP-aware. Do not mail `inferred_candidates` without a second source.