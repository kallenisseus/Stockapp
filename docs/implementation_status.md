# Implementation Status

Last updated: 2026-05-10

This file is the short project status snapshot. Keep detailed architecture in
`docs/architecture_structure.md`, AI runtime details in `ai_chat/README_AI.md`,
and intelligence-fetching details in `docs/company-intelligence.md`.

## Current Main State

- Django app with server-rendered templates plus browser JS for dynamic sections.
- User watchlist, preferences, paper portfolio, positions, transactions, and
  profile flows are implemented.
- Stock pages use stored price/metric snapshots, stock summaries, information
  and news sections, and stock-specific AI.
- Home page has general Home AI and Prediction AI.
- AI services are split by product concept under `ai_chat/services/`.
- LLM behavior instructions now live in markdown under
  `ai_chat/services/*/prompt_text/`.
- Exact schemas, context building, enforcement, persistence, and rendering remain
  in Python.

## Implemented AI Areas

- `stock_ai`: stock-page question answering.
- `home_ai`: general homepage/watchlist chat.
- `prediction_ai`: portfolio next-action recommendation.
- `stock_overview_ai`: shared company overview and rolling thesis memory.
- `report_summary_ai`: structured extraction from reports, filings, and
  prospectuses.
- `stock_scenario_ai`: reusable bull/base/bear scenario memory.
- `intelligence_item_ai`: reusable AI fields on stored company intelligence rows.

## Implemented Intelligence/Data Areas

- Company intelligence refresh is organized under `news/company_intelligence/`.
- Refresh uses company site data, SEC filings, FI PDMR feeds, profile metrics,
  and stored DB rows.
- New company intelligence rows are stored idempotently by URL.
- Report summaries and item summaries are generated on stored rows and reused.
- `Company.last_intelligence_check_at` controls repeated external checks.
- Global intelligence uses RSS feeds with TTL and cache lock behavior.

## Recently Completed Cleanup

- Replaced inline Python prompt strings with markdown prompt text files.
- Added repo-level `AGENTS.md` with layout, commands, conventions, constraints,
  and verification rules.
- Updated `docs/agents/` specialist briefs to point back to `AGENTS.md`.
- Removed stale `ai_chat/services/prediction/prompts.py`, leaving
  `prediction_ai` as the active prediction prompt path.

## Planned / Candidate Work

- Add LangGraph orchestration for `prediction_ai` only, keeping existing
  context, LLM, enforcement, store, and render modules as the real logic.
- Add a backend prediction lock or cooldown if repeated prediction clicks become
  expensive.
- Continue reducing stale compatibility files when imports prove they are unused.
- Improve tests around company intelligence freshness and summary reuse.

## Standard Verification

Use the Windows virtual environment:

```powershell
.venv\Scripts\python.exe manage.py check
.venv\Scripts\python.exe manage.py test ai_chat
.venv\Scripts\python.exe manage.py test news stocks users search
.venv\Scripts\python.exe manage.py makemigrations --check --dry-run
```
