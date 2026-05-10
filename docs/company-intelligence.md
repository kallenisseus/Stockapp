# Company Intelligence

Last updated: 2026-05-10

Company intelligence is the data pipeline that gathers company news, reports,
filings, insider items, and profile metrics. It stores raw rows first, then adds
reusable generated summaries so Prediction AI and Stock AI do not need to
reprocess the same item every run.

## Main Runtime Path

- `news/company_intelligence/refresh.py`
  - Main orchestration for one company.
  - Checks `Company.last_intelligence_check_at`.
  - Fetches external sources only when needed or when forced.
  - Creates new rows and triggers summaries for new/missing items.
- `news/company_intelligence/storage.py`
  - DB read/write helpers.
  - Creates new `CompanyIntelligenceItem` rows.
  - Skips duplicate URLs.
- `news/company_intelligence/stock_news.py`
  - Company website/news extraction from scraped source rows.
- `news/company_intelligence/reports.py`
  - Report and filing link shaping.
- `news/company_intelligence/insider_trades.py`
  - SEC/FI insider item shaping and deterministic insider summary fields.
- `news/company_intelligence/news_ai.py`
  - Fills reusable AI fields for news rows.
- `news/company_intelligence/report_ai.py`
  - Extracts report text and stores structured report summaries.
- `news/company_intelligence/company_profile.py`
  - Profile and market metric fetching.
- `news/company_intelligence/regulatory_sources.py`
  - SEC and FI PDMR source integrations.

## External Sources

- Company website discovered from `Company.website` or profile data.
- SEC ticker map and submissions feed for US-listed companies.
- FI/PDMR feeds where available.
- Profile/market data used for metrics such as P/E, market cap, beta, and
  currency.

## Stored Model

Model: `news.CompanyIntelligenceItem`

```json
{
  "raw_fields": {
    "company": "...",
    "category": "news | reports | insider",
    "title": "...",
    "url": "...",
    "source": "...",
    "form_label": "...",
    "item_date": "..."
  },
  "reusable_ai_fields": {
    "ai_summary": "...",
    "ai_why_it_matters": "...",
    "ai_direction": "positive | negative | mixed | neutral | uncertain",
    "ai_horizon_relevance": "high | medium | low | uncertain",
    "ai_summary_generated_at": "..."
  },
  "report_only_fields": {
    "report_excerpt": "...",
    "report_summary": {},
    "report_summary_schema_version": 2,
    "report_summary_generated_at": "..."
  }
}
```

## Report Summary Shape

`report_summary` is structured so later AI flows can use report substance without
downloading or rereading the report.

```json
{
  "summary": "...",
  "period": "...",
  "revenue": "...",
  "revenue_growth": "...",
  "gross_margin": "...",
  "ebit": "...",
  "ebit_margin": "...",
  "net_income": "...",
  "eps": "...",
  "cash": "...",
  "debt": "...",
  "free_cash_flow": "...",
  "guidance": "...",
  "capex": "...",
  "order_backlog": "...",
  "customer_concentration": "...",
  "management_tone": "...",
  "red_flags": ["..."],
  "why_it_matters_5_20d": ["..."],
  "why_it_matters_long_term": ["..."],
  "special_situations": []
}
```

## Refresh Rules

- Normal prediction refresh should call company intelligence with `force=False`.
- If the company was checked recently, use DB rows.
- If external fetch finds existing URLs, skip creating duplicates.
- Generate summaries for new rows or missing summary fields.
- Insider items usually do not need an LLM; they get direct reusable fields from
  the transaction metadata.

## Command Line

Fetch one company:

```powershell
.venv\Scripts\python.exe manage.py fetch_company_intelligence AAK
```

## Verification

- Test duplicate URL handling.
- Test freshness behavior through `last_intelligence_check_at`.
- Test missing summary generation and stale report schema regeneration.
- Run:

```powershell
.venv\Scripts\python.exe manage.py check
.venv\Scripts\python.exe manage.py test news ai_chat stocks
```
