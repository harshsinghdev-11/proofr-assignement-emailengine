# founder-finder

Find founder **business emails** for startups: scrape and search the public web, attribute **published** addresses to named founders, suggest and verify candidates when nothing is published.

**Path:** `C:\Users\harsh\Desktop\founder-finder`  
**Version:** `0.5.0` (see `src/founder_finder/__init__.py`)

**Continuity:** [`AGENT_HANDOFF.md`](AGENT_HANDOFF.md) — Proofr integration, India seeds, locked rules.

---

## Milestone: first looped published founder email (Mem0)

| Field | Value |
|-------|--------|
| **Company** | [Mem0](https://mem0.ai) (`mem0.ai`) |
| **Founder** | Taranjeet Singh (seed name from [`data/founder_seeds.example.csv`](data/founder_seeds.example.csv)) |
| **Email** | `taranjeet@mem0.ai` |
| **Export** | [`data/founder_loop_export.json`](data/founder_loop_export.json) (loop 3 batch) |

**What it passed (pipeline rules)**

- **Looped knowledge (0–3):** MX, light + full site scrape, YC index + page, web search, press, git attempt.
- **Published gate:** `email_confidence: published`, on-domain `@mem0.ai`, non-generic, attributed to the seeded founder.
- **Public evidence:** address appears on [YC company page](https://www.ycombinator.com/companies/mem0) (primary evidence for Mongo `email.evidence`).

**Supplementary checks (Dec 2025)**

| Check | Result |
|-------|--------|
| Reacher **syntax** | Valid |
| Reacher **MX** | Google Workspace, `accepts_mail: true` |
| Reacher **SMTP RCPT** | Inconclusive (`is_reachable: unknown` — WSL/network blocked port 25 on dev machine) |

SMTP verification does **not** upgrade an address to `published`; it is optional follow-up before outreach.

**Proofr import (founders collection):**

```powershell
cd C:\Users\harsh\Desktop\proofr\proofr-backend
uv run python scripts\import_founders_from_json.py C:\Users\harsh\Desktop\founder-finder\data\founder_loop_export.json
```

Upserts `founderId` `mem0-ai-taranjeet-singh` with `email.label: published`.

---

## Two ways to run

| Mode | Entry | You provide | Best for |
|------|--------|-------------|----------|
| **Legacy** | `founder-finder <url>` | URL only (names discovered) | Quick scrape, old `export_proofr_seed.py` batch |
| **Looped (recommended)** | `--seeds-csv` or `--founder-name` | URL + **founder name** | Proofr `companies`, pattern + LLM + bulk SMTP verify |

Looped logic lives in `lookup_founder_email()` ([`orchestrator.py`](src/founder_finder/orchestrator.py)). Legacy logic is `lookup_company()` ([`pipeline.py`](src/founder_finder/pipeline.py)).

---

## Looped pipeline (full flow)

```mermaid
flowchart TB
  seed[FounderSeed url founder_name github_org loop_cap]
  L0[Loop0 MX DNS]
  L1[Loop1 site_light YC]
  L2[Loop2 site_full web_search press]
  L3[Loop3 blog pdf conference git]
  pub[Published attribution rules plus optional LLM on pool]
  cand[Candidates pattern git weak LLM suggest]
  ver[Optional Reacher verify all candidates]
  out[founder_loop_export.json]

  seed --> L0 --> L1 --> L2 --> L3
  L1 --> pub
  L2 --> pub
  L3 --> pub
  pub -->|founder_email published| out
  pub -->|none| cand --> ver --> out
```

### Resolution order (what counts as “the email”)

1. **`founder_email`** + `email_confidence: published` — on-domain, non-generic, tied to founder name via rules or LLM **only from addresses already found on the web** ([`attribution.py`](src/founder_finder/attribution.py)).
2. **`founder_email_verified`** + `email_source: smtp_probe` — Reacher says deliverable (not the same as published; use for `companies` when you accept SMTP).
3. **Neither** — Mongo `companies` import falls back to `demo@gmail.com` unless you set email manually.

Pattern guesses and LLM-suggested addresses are **never** promoted to `published` without web evidence.

---

## Knowledge loops (priority tiers)

Each loop **adds** to a shared [`KnowledgeBundle`](src/founder_finder/knowledge.py) (`published` emails, text excerpts, git hints, `sources_used`). After loops 1–2, if a published attributed email exists and `stop_on_published` is on, deeper loops and LLM/verify can be skipped.

| Loop | `max_loop` | Sources | Modules |
|------|------------|---------|---------|
| **0** | `0` | MX lookup only | [`mx.py`](src/founder_finder/mx.py) |
| **1** | `≥1` | Homepage + contact/about (light crawl), YC index + page | [`scraper.fetch_site_light`](src/founder_finder/scraper.py), [`yc.py`](src/founder_finder/yc.py) |
| **2** | `≥2` | Full site (~20 paths), DuckDuckGo + Wikipedia, India press | [`scraper.fetch_site`](src/founder_finder/scraper.py), [`search_web.py`](src/founder_finder/search_web.py), [`press.py`](src/founder_finder/press.py) |
| **3** | `≥3` | Blog posts, PDFs, conference/speaker DDG hits, Git `git log` emails | [`sources/*`](src/founder_finder/sources/) |

**Loop 3 notes**

- **PDF:** `pip install -e ".[pdf]"` (PyMuPDF). Skipped if not installed.
- **Git:** needs `git` on PATH; optional `github_org` in seeds, or org link from homepage HTML.
- **Press / conference search:** DuckDuckGo HTML — often returns few results on some networks.

YC company list caches to `%USERPROFILE%\.founder-finder\yc_companies_all.json` (~11MB first download).

---

## After knowledge: candidates and LLM

### Deterministic candidates ([`candidates.py`](src/founder_finder/candidates.py))

Merged list `candidate_emails[]` with `origin`:

- `published` — already attributed  
- `git_log` — `@domain` from commit history with author name match  
- `pattern` — `first`, `first.last`, `firstlast`, `flast`, etc. from [`pattern.py`](src/founder_finder/pattern.py)  
- `weak_local_match` — on-domain email whose local-part matches founder but weak snippet  
- `llm_suggest` — from Ollama (below)

Legacy field `inferred_candidates` mirrors non-published rows for older scripts.

### Three LLM roles ([`extract_llm.py`](src/founder_finder/extract_llm.py), [`llm_candidates.py`](src/founder_finder/llm_candidates.py))

| Role | When | May invent `@domain`? |
|------|------|------------------------|
| `extract_with_llm` | Legacy pipeline, no names found | No (names only) |
| `attribute_emails_with_llm` | Published pool exists | **No** — pick from list only |
| `suggest_emails_with_llm` | Looped pipeline after loop 2 (light) and/or loop 3 (rich) | **Yes** — hypotheses for verify only |

**Ollama:** `OLLAMA_HOST` (default `http://localhost:11434`), `OLLAMA_MODEL` (default `qwen2.5:3b`). Disable with `--no-llm-suggest` or `--no-llm` (attribute only).

---

## SMTP verification

| Flag | Behavior |
|------|----------|
| `--verify` | **Legacy** only: up to **2** `inferred_candidates` + catch-all probe |
| `--verify-all-candidates` | **Looped:** up to **12** candidate probes + catch-all (default delay 0.5s between probes) |

**Reacher (recommended on Windows):** no official Windows binary — install via WSL:

```powershell
.\scripts\install-reacher.ps1
```

Uses `bin\check_if_email_exists.cmd`. If Reacher is missing, set `FOUNDER_FINDER_SMTP_PROBE=1` for a weaker SMTP fallback.

**Accept-all domains:** verification is untrusted; `best_verified_email` is not set.

---

## Locked rules

- `founder_email` / `founders` Mongo import: **`published` only** with evidence.
- `inferred_candidates`, `candidate_emails` (pattern / LLM): **not** published without a public source.
- No LinkedIn automation, people-search APIs, or bought lists.
- Business `@company` only for outreach; freemail flagged, not used as founder email.

---

## Setup

```powershell
cd $env:USERPROFILE\Desktop\founder-finder
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e .

# Optional
ollama pull qwen2.5:3b
pip install -e ".[pdf]"
.\scripts\install-reacher.ps1
```

Environment: `.env` may hold `MONGO_URI` for Proofr (do not commit). Founder-finder does not require Mongo to run exports.

---

## Usage

### Looped pipeline (name-first)

**1. Seeds file** — copy [`data/founder_seeds.example.csv`](data/founder_seeds.example.csv) to `data/founder_seeds.csv`:

```csv
url,founder_name,github_org,company_name,loop_cap
https://cardboard.ai,Saksham Aggarwal,cardboard-ai,Cardboard,3
```

**2. Run batch:**

```powershell
.\.venv\Scripts\python scripts\run_founder_email_loops.py `
  -f data\founder_seeds.csv `
  --max-loop 3 `
  -o data\founder_loop_export.json

# With Reacher on all candidates (slow)
.\.venv\Scripts\python scripts\run_founder_email_loops.py `
  -f data\founder_seeds.csv --max-loop 3 --verify-all-candidates -o data\founder_loop_export.json
```

**CLI equivalents:**

```powershell
founder-finder --seeds-csv data\founder_seeds.csv --max-loop 3 --json -o data\founder_loop_export.json
founder-finder https://mem0.ai --founder-name "Taranjeet Singh" --max-loop 2 --verify-all-candidates --json
```

| Flag | Meaning |
|------|---------|
| `--seeds-csv` | CSV/JSON with `url`, `founder_name`, optional `github_org`, `loop_cap` |
| `--founder-name` | Repeatable; use with a single URL |
| `--max-loop` | `0`–`3` — highest knowledge tier to run |
| `--verify-all-candidates` | Looped Reacher on candidate list |
| `--no-llm-suggest` | Skip Ollama email suggestions |
| `--llm-rich-only` | Skip light LLM pass; rich pass after loop 3 only |
| `--no-search` | Skip web + press (loop 2) |
| `--no-yc` | Skip YC |
| `--no-llm` | Skip LLM attribution on published pool |
| `-o` / `--output` | Write JSON to file |

### Legacy URL-only

```powershell
founder-finder https://example.com --json
founder-finder --file data\proofr_seed_urls.txt --json
founder-finder https://example.com --no-search --verify --json
```

Batch export (legacy, no founder names in input):

```powershell
.\.venv\Scripts\python scripts\export_proofr_seed.py -f data\proofr_seed_urls.txt -o data\proofr_export.json
```

---

## Proofr / MongoDB

| Collection | Import script | Email rule |
|------------|---------------|------------|
| **`founders`** | `proofr-backend/scripts/import_founders_from_json.py` | **Published only** |
| **`companies`** | `proofr-backend/scripts/import_companies_from_json.py` | Published → `smtp_probe` (`founder_email_verified`) → `demo@gmail.com` |

```powershell
cd C:\Users\harsh\Desktop\proofr\proofr-backend
uv run python scripts\import_companies_from_json.py C:\Users\harsh\Desktop\founder-finder\data\founder_loop_export.json
```

Company docs include `founderEmailSource`: `published` | `smtp_probe` | `demo`.

India URL list (legacy batch, no names): [`data/proofr_seed_urls.txt`](data/proofr_seed_urls.txt).

---

## Key JSON fields

### Looped export (`FounderEmailLoopResult`)

| Field | Meaning |
|-------|---------|
| `founder_name_input` | Your seed name |
| `founder_email`, `email_confidence`, `email_evidence` | **Published** only |
| `founder_email_verified`, `email_source` | SMTP best guess (`smtp_probe`) |
| `knowledge_loops_run`, `sources_used` | Which tiers ran |
| `candidate_emails` | Ranked list with `origin`, `rank`, `note` |
| `llm_suggestions` | Raw Ollama suggest output |
| `email_pattern`, `mx`, `smtp_verification` | Pattern + DNS + verify report |
| `yc`, `fallback_contacts`, `personal_risk_emails` | Same as legacy |
| `compliance` | Tags e.g. `llm_suggestions_are_not_published`, `smtp_probe_not_published` |

### Legacy export (`CompanyEmailResult`)

`founder_name`, `founders[]`, `inferred_candidates`, `manual_next_steps` — see [`pipeline.py`](src/founder_finder/pipeline.py).

---

## Project layout

```
founder-finder/
  README.md
  AGENT_HANDOFF.md
  data/
    founder_seeds.example.csv
    proofr_seed_urls.txt
  scripts/
    run_founder_email_loops.py   # looped batch
    export_proofr_seed.py        # legacy batch
    install-reacher.ps1
  src/founder_finder/
    orchestrator.py              # looped entry
    pipeline.py                  # legacy entry
    knowledge.py seeds.py candidates.py llm_candidates.py
    scraper.py emails.py attribution.py pattern.py verify.py
    search_web.py press.py yc.py yc_index.py mx.py extract_llm.py
    sources/                     # loop 3: blogs, pdfs, conferences, github_git
    cli.py
```

---

## Compliance

Business addresses only; verify before outreach; DPDP-aware. Do not treat `smtp_probe` or LLM suggestions as proof of public publication. Do not mail `inferred_candidates` without a second source.