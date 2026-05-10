# Project Structure Guide

Last updated: 2026-05-10

This project uses a Django feature-first layout. Keep product concepts visible
in folder names and keep orchestration readable before adding abstraction.

## Top-Level Layout

- `stockapp/`: Django settings, root URLs, shared configuration.
- `home/`: home page view/template.
- `users/`: profile, watchlist, paper portfolio, portfolio endpoints.
- `search/`: company model, search, company metadata.
- `stocks/`: stock detail pages, market data, charting, stock AI context.
- `news/`: global/company intelligence, news views, stored intelligence rows.
- `ai_chat/`: AI models, services, prompts, prediction/home/stock endpoints.
- `templates/`: shared templates.
- `static/`: shared and page-specific CSS/JS.
- `docs/`: architecture, status, dataflow, and agent notes.

## AI Service Layout

Active AI services live under `ai_chat/services/`:

- `ai_common/`
  - Shared OpenAI client, text helpers, schema helpers, markdown prompt loader.
- `stock_ai/`
  - Stock-page Q&A.
- `home_ai/`
  - General homepage/watchlist chat.
- `prediction_ai/`
  - Portfolio next-action prediction.
  - Main flow: context -> LLM -> enforce -> store -> render.
- `prediction_ai/inputs/`
  - Numbers, company news, reports, insider trades, global news, overview memory.
- `stock_overview_ai/`
  - Shared static company overview and rolling thesis memory.
- `report_summary_ai/`
  - Structured report/prospectus extraction.
- `stock_scenario_ai/`
  - Bull/base/bear scenario memory.
- `intelligence_item_ai/`
  - Reusable summary/why/direction/relevance fields on intelligence rows.

Prompt behavior lives in `prompt_text/*.md`. Exact response schemas and context
injection stay in Python.

## Prediction AI Runtime

Prediction should stay readable in this order:

```text
build context
call LLM
enforce hard rules
store memory
render response
```

Important boundaries:

- `prediction_ai/context.py`: combines portfolio, stock packets, memory, and
  fresh evidence.
- `prediction_ai/llm.py`: prompt call, response schema, JSON parsing.
- `prediction_ai/enforce.py`: hard constraints only.
- `prediction_ai/store.py`: user stock memory updates.
- `prediction_ai/render.py`: frontend/chat payload.

Candidate next step: add LangGraph orchestration around these same modules,
without moving the real business logic into graph nodes.

## Company Intelligence Layout

Company intelligence lives under `news/company_intelligence/`:

- `refresh.py`: main orchestration.
- `storage.py`: DB helpers and duplicate handling.
- `stock_news.py`: company news extraction.
- `reports.py`: reports/filing extraction.
- `insider_trades.py`: insider item shaping and direct summary fields.
- `news_ai.py`: news/item summary generation.
- `report_ai.py`: report extraction and summary generation.
- `company_profile.py`: profile and metrics.
- `regulatory_sources.py`: SEC and FI integrations.
- `common.py`: shared helpers.

## Stock/Data Layout

- `stocks/services/`
  - `stock_detail_page.py`, `ai_context.py`, and stock-page orchestration.
- `stocks/market_data/`
  - Quote/symbol provider concerns.
- `stocks/charting/`
  - Chart payload helpers.
- `stocks/history_store/`
  - Stored price and metric snapshots.
- `stocks/history.py`
  - Compatibility facade; keep thin.

## Frontend Layout

- `static/global/css/main.css`
- `static/global/js/app.js`
- `static/home/css/pages/home.css`
- `static/home/js/pages/home_ai.js`
- `static/stocks/css/pages/stock_detail.css`
- `static/stocks/js/pages/stock_detail.js`
- `static/stocks/js/pages/stock_detail_portfolio_ai.js`
- `static/users/css/pages/profile.css`
- `static/users/js/pages/profile_watchlist.js`

Template rule:

- Avoid large inline `<style>` or `<script>` blocks.
- Keep page styles in `static/<app>/css/pages/`.
- Keep page scripts in `static/<app>/js/pages/`.
- Browser JS should call Django JSON endpoints; it should not own business logic.

## Compatibility Rule

Compatibility facades are allowed only when existing imports need them. They
should stay thin and should not become the real implementation again.

Current examples:

- `ai_chat/services/assistant.py`
- `ai_chat/services/openai_client.py`
- `ai_chat/services/stock_memory.py`
- `stocks/history.py`

## Documentation Rule

When structure changes, update the related docs in the same work:

- `AGENTS.md` for repo workflow rules.
- `ai_chat/README_AI.md` for AI architecture.
- `docs/implementation_status.md` for high-level progress.
- `docs/company-intelligence.md` for intelligence fetching/storage.
- `docs/ai_dataflow_visuals.md` for diagrams.
- `docs/architecture_structure.md` for folder ownership.
