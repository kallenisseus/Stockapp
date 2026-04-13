# Project Structure Guide

This project uses a pragmatic feature-first layout.

## Why
- Keep related logic close together.
- Reduce large mixed-responsibility files.
- Make imports and file names predictable.
- Keep behavior stable while improving navigation speed.

## Current Hotspots We Addressed
- `stocks/templates/stocks/stock_detail.html` had a large inline CSS + JS block.
- `users/templates/users/profile.html` had inline CSS + JS.
- `stocks/history.py` mixed price + metric storage logic in one file.
- `stocks/views.py` mixed HTTP concerns and chart-data orchestration.
- `news/services.py` was a large multi-concern module.

## Target Layout Pattern

### Stocks
- `stocks/views.py`
  - HTTP and response concerns only.
- `stocks/services/`
  - orchestration flows and use-cases.
  - example: `stock_detail_page.py`.
- `stocks/market_data/`
  - quote/symbol handling and provider-level concerns.
- `stocks/charting/`
  - chart tick/label placement and chart-specific shaping helpers.
- `stocks/history_store/`
  - persisted price/metric history logic split by concern:
  - `price_history.py`
  - `metric_history.py`
- `stocks/history.py`
  - compatibility facade; keep thin.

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
  - `price_history.py`
  - `metric_history.py`
- Avoid generic “grab-bag” names for feature logic.

## Import Rules
- Prefer imports from the feature package that owns the behavior.
- Keep compatibility facades (`news/services.py`, `stocks/history.py`) thin.
- New code should avoid adding logic back into compatibility modules.

## Refactor Rule of Thumb
When a module grows beyond one concern:
1. Extract orchestration to `services/` (or feature root orchestrator).
2. Extract provider-facing code to `integrations`-style modules (here: `market_data`, `regulatory_sources`).
3. Extract parsing/normalization helpers to dedicated modules.
4. Keep behavior unchanged unless a change is required for correctness.
