# Project Structure Guide

This project uses a pragmatic feature-first layout.

## Why
- Keep related logic close together.
- Reduce large mixed-responsibility files.
- Make imports and file names predictable.
- Keep behavior stable while improving navigation speed.

## Current Hotspots We Addressed
- `stocks/templates/stocks/stock_detail.html` had a large inline CSS + JS block.
- `users/templates/users/profile.html` had mixed profile + portfolio concerns.
- `stocks/history.py` mixed price + metric storage logic in one file.
- `stocks/views.py` mixed HTTP concerns and chart-data orchestration.
- `news/services.py` was a large multi-concern module.

## Target Layout Pattern

### Stocks
- `stocks/views.py`
  - HTTP and response concerns only.
- `stocks/services/`
  - orchestration flows and use-cases.
  - examples: `stock_detail_page.py`, `ai_context.py`.
- `stocks/market_data/`
  - quote/symbol handling and provider-level concerns.
- `stocks/charting/`
  - chart tick/label placement and chart-specific shaping helpers.
- `stocks/history_store/`
  - persisted price/metric history logic split by concern:
  - `price_history.py`
  - `metric_history.py`
- `stocks/models.py::StockAISummary`
  - compact DB-backed AI summary cache per company/currency.
- `stocks/history.py`
  - compatibility facade; keep thin.

### Users / Paper Portfolio
- `users/models.py`
  - `PaperPortfolio`, `PaperPosition`, `PaperTransaction`.
- `users/portfolio.py`
  - virtual budget orchestration and paper transaction execution.
  - atomic buy/sell, valuation calculations, cursor pagination, chart marker payloads.
- `users/portfolio_views.py`
  - portfolio JSON API endpoints for summary/holdings/transactions/budget/trade writes.

### AI Assistant
- `ai_chat/services/assistant.py`
  - response orchestration for stock-specific and homepage assistants.
  - metric explanations, document summaries, and simulated outlook formatting.
- `stocks/services/ai_context.py`
  - compact retrieval/context builders and summary refresh pipeline.

### News / Company Intelligence
- `news/company_intelligence/company_intelligence.py`
  - orchestration of company intelligence payload.
- `news/company_intelligence/company_profile.py`
  - profile fetch + metric formatting.
- `news/company_intelligence/company_site_scraper.py`
  - company website/feed crawling and extraction.
- `news/company_intelligence/regulatory_sources.py`
  - SEC + FI PDMR integrations.
- `news/company_intelligence/common.py`
  - shared text/date/domain matching and sorting helpers.
- `news/services.py`
  - compatibility facade; keep thin.

### Frontend Assets
- `static/stocks/css/pages/stock_detail.css`
- `static/stocks/js/pages/stock_detail.js`
- `static/stocks/js/pages/stock_detail_portfolio_ai.js`
- `static/home/css/pages/home.css`
- `static/home/js/pages/home_ai.js`
- `static/users/css/pages/profile.css`
- `static/users/js/pages/profile_watchlist.js`

Template rule:
- Avoid inline `<style>` blocks.
- Move page-specific styles to `static/<app>/css/pages/...`.
- Move large page scripts to `static/<app>/js/pages/...`.

## Naming Rules
- Prefer explicit names:
  - `company_intelligence.py`
  - `company_site_scraper.py`
  - `stock_detail_page.py`
  - `ai_context.py`
  - `portfolio.py`
  - `portfolio_views.py`
  - `price_history.py`
  - `metric_history.py`
- Avoid generic grab-bag names for feature logic.

## Import Rules
- Prefer imports from the feature package that owns the behavior.
- Keep compatibility facades (`news/services.py`, `stocks/history.py`) thin.
- New code should avoid adding logic back into compatibility modules.

## Refactor Rule of Thumb
When a module grows beyond one concern:
1. Extract orchestration to `services/` (or feature root orchestrator).
2. Extract provider-facing code to integration-style modules (`market_data`, `regulatory_sources`).
3. Extract parsing/normalization helpers to dedicated modules.
4. Keep behavior unchanged unless a change is required for correctness.
