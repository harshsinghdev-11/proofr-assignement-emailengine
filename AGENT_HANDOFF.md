# Agent handoff — founder-finder → Proofr India founder database

**Handoff date:** 2025-12-07  
**Canonical repo path:** `C:\Users\harsh\Desktop\founder-finder`  
**Related repo:** `C:\Users\harsh\Desktop\proofr\proofr-backend`  
**Package version:** `0.4.0` (`src/founder_finder/__init__.py`)

This document is for the **next agent**. Read it fully before writing code or running long batch jobs.

---

## 1. Mission (what the user wants)

Build an **India startup** founder database for **Proofr** (MongoDB `founders` collection): founder identity + **`email.address` only when published on the public web**, with evidence. Target was discussed as **~20 founders with emails**; **not achieved for India** with automated scrape alone.

**User’s career filter (not implemented yet):** companies that **build software / solve hard tech problems** (C++, scaled systems, product engineering)—**not** full-stack website builders, agencies, or “we use tech” shops.

**User’s six companies (seed):**

| Company | Domain / URL |
|---------|----------------|
| Zerodha | `zerodha.com` |
| Postman | `postman.com` |
| Exotel | `exotel.com` |
| Proofr | `https://highfinanceresidency.com` (user linked `#faq` — confirm correct legal entity URL) |
| Skyroot Aerospace | `skyroot.in` |
| Netradyne | `netradyne.com` |

---

## 2. Locked product rules (do not break)

1. **`founder_email` / Proofr import:** **published only** — `email_confidence` must be `published` with `email_evidence` (URL + snippet).
2. **Published wins** — never promote `inferred_candidates` or pattern guesses into `founder_email`.
3. **No** people-search sites, bought lists, LinkedIn automation.
4. **Business `@company` only** for recommended outreach; freemail → flag, do not import as founder email.
5. **SMTP verify (`--verify`):** max **2 probes** per company; skip when `founder_email` already published; Reacher via WSL on Windows.
6. **Mongo import:** **upsert** by `founderId`; user confirmed duplicate handling = upsert.
7. **Geography:** user asked for **India startups only** in seed list — see `data/proofr_seed_urls.txt`. Remove or avoid polluting Mongo with US test rows (Resend, etc.) unless user says otherwise.
8. **Git:** do **not** commit unless user explicitly asks. **Never commit `.env`** or secrets.

---

## 3. What is built (completed phases)

| Phase | Feature | Key modules |
|-------|---------|-------------|
| P1 | Scrape, published email extraction, attribution, CLI, batch CSV | `scraper.py`, `emails.py`, `attribution.py`, `pipeline.py`, `cli.py` |
| P2 | YC OSS index cache + `/founders/` link parsing | `yc_index.py`, `yc.py` |
| P3 | `email_pattern`, `inferred_candidates`, `mx` | `pattern.py`, `mx.py` |
| P4 | Reacher `--verify`, `smtp_verification` | `verify.py`, `scripts/install-reacher.ps1` |
| Proofr bridge | JSON → Mongo upsert + embeddings | `proofr-backend/scripts/import_founders_from_json.py` |
| Batch export | URL list → JSON | `scripts/export_proofr_seed.py` |

**LLM:** Ollama (`extract_llm.py`) — founder naming; published-pool attribution only. **Planned:** `llm_candidates.py` suggests `@domain` hypotheses from knowledge bundle (light after Loop 2, rich after Loop 3); see plan `looped_founder_email_pipeline`. Suggestions never become `published` without scraper evidence; verify via Reacher for `companies` `smtp_probe`.

---

## 4. Repository layout (founder-finder)

```
founder-finder/
  AGENT_HANDOFF.md          ← this file
  README.md
  pyproject.toml
  .env                      ← MONGO_URI, MONGO_DB_NAME (user); do not commit
  data/
    proofr_seed_urls.txt    ← India-only URL list (~36 domains)
    user_companies_summary.json  ← user’s 6 + public founder names, mostly no email
    proofr_export.json      ← last full export (38 URLs, OLD mixed list incl. non-India)
    proofr_export_published.json ← only rows with published emails (was: Resend only)
    proofr_published_merged.json ← manual merge Resend + Bucket (non-India tests)
  scripts/
    export_proofr_seed.py
    install-reacher.ps1 + install-reacher.sh
    scan_yc_for_published_emails.py  ← global YC scan; user deprecated for India-only workflow
  bin/                      ← generated: check_if_email_exists.cmd (gitignored)
  tools/reacher/            ← Linux binary via WSL (gitignored)
  src/founder_finder/       ← Python package
```

**Stale / duplicate path:** `C:\Users\harsh\Projects\founder-finder` may exist from early work — **use Desktop path** as canonical.

---

## 5. Proofr backend integration

**Path:** `C:\Users\harsh\Desktop\proofr\proofr-backend`

**Mongo founder document shape** (see `proofr/mongo_store.py` → `founder_profile_from_doc`):

- `founderId`, `fullName`, `companyName`, `domain`, `sector`, `role`, `sourceUrl`
- `facts`: `{ education, companies, skills, interests }` — import script uses **minimal** facts today
- `email`: `{ address, label: "published", evidence: [...] }`
- `embedding`: from `embed_text()` on import (sentence-transformers; slow first run)

**Import:**

```powershell
cd C:\Users\harsh\Desktop\proofr\proofr-backend
uv run python scripts/import_founders_from_json.py C:\Users\harsh\Desktop\founder-finder\data\proofr_export_published.json
# --dry-run first
```

**Env:** `MONGO_URI` and `MONGO_DB_NAME` live in `founder-finder/.env` (user); `import_founders_from_json.py` also tries `proofr-backend/.env` and founder-finder `.env`. **Do not paste credentials into docs or chat.**

**Known Mongo state (as of handoff):** user ran successful upsert for **2 Resend founders** (test, **not India**). Clean-up pending if India-only DB required.

---

## 6. Results so far (honest metrics)

| Item | Result |
|------|--------|
| User’s 6 India companies — **published founder email** | **0** (automated) |
| Postman — founder **names** from crawl | **3** (Asthana, Sobti, Kane); emails **none** published |
| Last `proofr_export.json` (38 URLs, mixed list) | **2** published founder emails total (**Resend** — US) |
| India-only list re-export after `proofr_seed_urls.txt` update | **Not run** to completion after list change |
| DuckDuckGo HTML search / press | Often **0 hits** on user’s Windows env — weak India press path |
| WSL Reacher install | Works; binary under `tools/reacher/`; wrapper `bin/check_if_email_exists.cmd` |

---

## 7. Pending work (prioritized for next agent)

### P0 — Product / data (user-facing)

1. **Re-run India export** with current `data/proofr_seed_urls.txt`:
   ```powershell
   cd C:\Users\harsh\Desktop\founder-finder
   .\.venv\Scripts\python scripts\export_proofr_seed.py --no-yc
   ```
   Decide: `--no-search` vs **enable search+press** (needed for India email yield).

2. **Reach ≥20 published founder emails (India)** OR report shortfall with evidence — user rule is **published only**, so expect heavy manual assist or press fix.

3. **Mongo hygiene:** remove non-India test founders (`resend-com-*`) if user wants India-only Proofr DB.

4. **Clarify Proofr company URL** (`highfinanceresidency.com` vs actual product domain).

### P1 — Engineering gaps

5. **Fix or replace DuckDuckGo HTML** in `search_web.py` / `press.py` (YourStory, Inc42, Entrackr) — consider Serper/Brave API, or direct RSS/article fetch.

6. **India press on by default** for `export_proofr_seed.py` when sourcing India list (flag `--india-press`).

7. **YC / Postman:** `lookup_yc_by_domain('postman.com')` returned **None** from OSS index — investigate website field in YC JSON or alternate domain.

8. **Founder names for India** when site is thin: optional Wikipedia/enrichment for **names only** (still no guessed emails).

### P2 — User’s “want to work at” filter (not started)

9. Add **`buildsTech` / `productType`** scoring: include B2B SaaS, fintech infra, deep tech; **exclude** website builders, agencies. Filter before Mongo import or tag in Mongo.

10. Align `sector` + `facts.skills` with Proofr matcher for user’s **C++ / scaled full-stack** CV.

### P3 — Handoff UX

11. **MCA / Zauba / Tofler:** assisted links or paste-to-parse (no aggressive scraping without user approval).

12. **Human CSV round-trip:** export founders with empty email + dork checklist; re-import when user adds evidence URL.

13. **Update README** to reference `AGENT_HANDOFF.md` and remove obsolete global YC batch guidance if India-only is final.

---

## 8. Known bugs / tech debt

- **Company name from title** sometimes wrong (e.g. Postman page title parsed as marketing line).
- **`bucket.co`** redirects to **reflag.com** — still valid published email on `/company`.
- **Long batch jobs** were **stopped by user** — avoid parallel huge YC scans without confirmation.
- **`export_proofr_seed.py`** stdout may buffer; use `python -u` or flush for progress.
- **Windows:** Reacher has **no native** binary — WSL path required (`scripts/install-reacher.ps1`).
- **Attribution** works well when About page embeds `Name <email@domain>` (Resend pattern); rare on Indian corporate sites.

---

## 9. User’s full methodology (reference — headings only)

Use this framework when extending the product:

- **A.** Founder identity (About/Team, directories, MCA/Zauba/Tofler, LinkedIn manual, right contact, YC)
- **B.** Find published email (Contact/Press/Legal/Blog, India press, social bios manual, dorks, Wayback, WHOIS)
- **C.** Email pattern (samples → variants; not in `founder_email`)
- **D.** Verify (MX, Reacher, accept-all, stop on bounce)
- **E.** Non-email routes (phone, form, intro, LinkedIn/X, EA)
- **F.** Avoid & compliance (DPDP, business-only, no automation spam)
- **G.** Architecture phases P1–P4 done; P5+ pending
- **H.** Product context: India, builds tech not website builders
- **I.** End-to-end pipeline
- **J.** Go beyond (press API, product-fit, MCA assist, Proofr loop)

---

## 10. Runbook (copy-paste)

```powershell
# Setup (once)
cd $env:USERPROFILE\Desktop\founder-finder
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e .
.\scripts\install-reacher.ps1   # optional, for --verify

# Single company
founder-finder https://zerodha.com --json

# India batch export
.\.venv\Scripts\python scripts\export_proofr_seed.py -f data\proofr_seed_urls.txt -o data\proofr_export.json

# Import published-only rows to Proofr
cd $env:USERPROFILE\Desktop\proofr\proofr-backend
uv run python scripts\import_founders_from_json.py ..\founder-finder\data\proofr_export_published.json --dry-run
```

**Ollama (optional):** `OLLAMA_MODEL` e.g. `qwen3.5:4b` or `qwen2.5:3b`.

---

## 11. Success criteria for next sprint

- [ ] `proofr_export_published.json` from **India-only** `proofr_seed_urls.txt` with counts documented
- [ ] User’s **6** companies in export with best-effort **names** + evidence URLs
- [ ] Every imported Mongo `email.label` = `published` with non-empty `evidence`
- [ ] No secrets committed; `.env` unchanged in git
- [ ] Short **RUN_REPORT.md** or comment in PR: URLs tried, published email count, blockers (DDG, etc.)

---

## 12. What NOT to do

- Do not fill `founder_email` with pattern guesses or `seed_demo_emails.py`-style `first@domain` demo addresses for this pipeline.
- Do not re-introduce heavy **global YC scanning** without user OK (India-only scope).
- Do not run **hours-long batch** without user approval after prior stop request.
- Do not expose `MONGO_URI` in markdown, commits, or logs.

---

## 13. Contact / context

User prefers **plan first**, then build; frustrated when agents scaffold without aligned spec. They use **Multitask Mode** sometimes — coordinate, don’t duplicate work.

When in doubt, ask: **(1)** published-only still strict? **(2)** India-only? **(3)** OK to import founders **without** email for names-only rows? (Currently import script **skips** no-email rows.)

---

*End of handoff.*