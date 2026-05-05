# AI Architecture

This document explains how the AI system is organized, what each AI area owns, what is stored in the database, and what goes into a prediction.

Use JSON blocks in this document only for real data shapes: stored fields, LLM context, and LLM output. Explanations use normal text so the README stays readable.

## Mental Model

The backend should mainly:
- Fetch data.
- Build reusable memory.
- Build fresh prediction context.
- Enforce hard portfolio rules.
- Store results.
- Render responses.

The LLM should mainly:
- Summarize evidence.
- Create stock overview memory.
- Create report summaries.
- Create bull/base/bear scenarios.
- Make the final prediction recommendation.

## AI Areas

### Stock AI

Location: `ai_chat/services/stock_ai/`

Purpose: answer questions about one stock page.

Main files:
- `context.py`: gathers stock-page context.
- `prompts.py`: defines the stock-chat prompt.
- `service.py`: calls the LLM.
- `render.py`: returns the response payload.
- `store.py`: documents that stock chat currently does not write its own chat-memory rows.

Stock AI can read stored memory, but it does not currently save a separate memory object for every chat answer.

### Home AI

Location: `ai_chat/services/home_ai/`

Purpose: answer general homepage and watchlist questions.

Main files:
- `context.py`: gathers homepage/watchlist context.
- `prompts.py`: defines the home-chat prompt.
- `service.py`: calls the LLM.
- `render.py`: returns the response payload.

### Prediction AI

Location: `ai_chat/services/prediction_ai/`

Purpose: choose the best next paper-portfolio move.

Main reading path:
1. `service.py`: full flow: build context, call LLM, enforce, store, render.
2. `context.py`: combines portfolio state, stock packets, memory, and constraints.
3. `llm.py`: contains the prediction prompt call, structured output schema, and JSON parsing.
4. `enforce.py`: applies only hard rules: whole shares, reserve cash, concentration, impossible actions.
5. `store.py`: saves user-specific stock memory after the enforced result.
6. `render.py`: shapes the frontend/chat response.

Prediction failure rule:
- If context building, LLM call, enforcement, or storage fails, the service returns a clear failure response.
- There is no hidden deterministic recommendation fallback.

## Supporting AI Memory Builders

### Stock Overview AI

Location: `ai_chat/services/stock_overview_ai/`

Purpose: create reusable company memory.

It writes:
- `CompanyAnalysisSummary`
- `CompanyAnalysisSummaryVersion`

It stores:
- Baseline memory: mostly static company overview, business model, investment profile, keywords, usual drivers, risks, sector sensitivity.
- Rolling memory: updated thesis, what changed, catalysts, risks, relevant evidence, macro evidence, causal price windows.

If Stock Overview AI fails, it raises or logs a clear failure. It does not save a fake deterministic company summary.

### Company Intelligence Ingestion

Location: `news/company_intelligence/`

Purpose: fetch company-specific news, reports, and insider disclosures, create new DB rows, and generate reusable summaries as early as possible.

Main files:
- `refresh.py`: readable orchestration flow.
- `stock_news.py`: company website/news update collection.
- `reports.py`: report/filing link collection.
- `insider_trades.py`: insider/PDMR/SEC insider rows plus deterministic insider signal fields.
- `storage.py`: create new URLs only and skip existing URLs.
- `news_ai.py`: generate news `ai_summary`, `ai_why_it_matters`, direction, and horizon relevance.
- `report_ai.py`: extract report text and generate structured `report_summary`.
- `company_site_scraper.py`: lower-level company website/feed scraping.
- `regulatory_sources.py`: lower-level SEC and FI PDMR source fetching.

Refresh flow:
1. If `Company.last_intelligence_check_at` is recent, skip external fetching and use DB rows.
2. Fetch latest external company/news/report/insider items only.
3. Compare items against the latest saved item date with a 2-day overlap.
4. Create only new URL rows.
5. Generate summaries for new company-news rows.
6. Generate structured summaries for new report rows.
7. Attach deterministic signal fields to new insider rows.
8. Mark `last_intelligence_check_at`.

Existing URLs are skipped. Existing AI summaries are not rewritten just because the same URL appears again.

### Intelligence Item AI

Location: `ai_chat/services/intelligence_item_ai/`

Purpose: reusable LLM helper for compact generated fields on a `CompanyIntelligenceItem`.

Normal company-news ingestion calls this through `news/company_intelligence/news_ai.py`. It can also repair missing fields on older rows if needed.

If Intelligence Item AI fails, it logs the failure and skips saving that row. It does not create a fake deterministic summary.

### Report Summary AI

Location: `ai_chat/services/report_summary_ai/`

Purpose: read report, filing, or prospectus text and store structured fundamental summaries on `CompanyIntelligenceItem`.

Main files:
- `service.py`: calls the LLM and normalizes the unsaved report summary payload.
- `prompts.py`: report-summary prompt and schema.
- `extract.py`: fetches PDF/HTML report text and extracts relevant lines.
- `store.py`: writes `report_excerpt`, `report_summary`, `report_summary_schema_version`, and `report_summary_generated_at`.

If Report Summary AI fails, it logs the failure and skips saving that row. It does not create a deterministic report summary.

### Stock Scenario AI

Location: `ai_chat/services/stock_scenario_ai/`

Purpose: create reusable bull/base/bear scenario memory for one stock.

Scenario memory is generated by the LLM from stored overview, report summaries, intelligence items, global items, valuation, and momentum. Prediction AI reuses the saved scenario memory instead of rebuilding bull/base/bear from scratch every click.

## Prediction Flow

When the user clicks prediction:
1. `prediction_ai/service.py` starts.
2. `prediction_ai/context.py` builds the full context.
3. `prediction_ai/inputs/*` gather stock-level inputs.
4. `prediction_ai/llm.py` sends the context to the LLM.
5. The LLM decides buy, sell, hold, trim, or rebalance.
6. `prediction_ai/enforce.py` applies hard portfolio rules.
7. `prediction_ai/store.py` saves user-specific stock memory.
8. `prediction_ai/render.py` builds the frontend response.

The key boundary:
- The LLM chooses the recommendation.
- The backend makes sure the recommendation is possible.

## Prediction Inputs

Prediction inputs live under `ai_chat/services/prediction_ai/inputs/`.

Files:
- `numbers.py`: latest price, 1d/1w/1m/3m returns, valuation, portfolio state, positions, recent watchlist additions.
- `overview.py`: static stock overview memory, rolling stock thesis, bull/base/bear scenario memory.
- `company_news.py`: latest company news, important company news, stored AI summaries for news rows.
- `reports.py`: latest report, fundamental snapshot, stored report summary.
- `insider_trades.py`: latest insider trades and stored AI summaries for insider rows.
- `global_news.py`: relevant macro/global news.

## Static vs Fresh Data

Static stock overview:
- Built by Stock Overview AI.
- Stored in `CompanyAnalysisSummary.baseline_*`.
- Rebuilt rarely.
- Used as persistent company background memory.

Fresh prediction data:
- Built by `prediction_ai/inputs/*`.
- Prediction checks company intelligence freshness on click, but external fetching is skipped when `Company.last_intelligence_check_at` is recent.
- Includes latest prices, returns, valuation, company news, reports, insider trades, global news, and portfolio state.

Reusable dynamic memory:
- `CompanyIntelligenceItem.ai_summary`
- `CompanyIntelligenceItem.report_summary`
- `CompanyScenarioSummary`
- `CompanyAnalysisSummary.rolling_*`
- `UserStockDecisionContext`

The point of reusable memory is to avoid making the LLM re-read and re-summarize the same data every run.

## How AI Data Is Stored

### Company Intelligence Items

Model: `news.CompanyIntelligenceItem`

Meaning: one row per company news/report/insider item.

```json
{
  "company_refresh_state": {
    "Company.last_intelligence_check_at": "last time external company intelligence sources were checked"
  },
  "raw_fields": {
    "company": "...",
    "category": "news | report | insider",
    "title": "...",
    "url": "...",
    "source": "...",
    "form_label": "...",
    "item_date": "..."
  },
  "generated_fields_all_item_types": {
    "ai_summary": "...",
    "ai_why_it_matters": "...",
    "ai_direction": "positive | negative | neutral | mixed",
    "ai_horizon_relevance": "low | medium | high",
    "ai_summary_generated_at": "..."
  },
  "generated_fields_reports_only": {
    "report_excerpt": "...",
    "report_summary": {},
    "report_summary_schema_version": 2,
    "report_summary_generated_at": "..."
  }
}
```

Current `report_summary` shape:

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
  "special_situations": [
    {
      "type": "ipo",
      "summary": "...",
      "why_it_matters": "...",
      "key_terms": [
        {
          "name": "ipo_price",
          "value": "..."
        }
      ],
      "risk_or_opportunity": "..."
    }
  ]
}
```

Report summary reuse rule:
- If `report_summary` is empty, generate it.
- If `report_summary_schema_version` is stale, regenerate it.
- If `report_summary` exists and schema version is current, reuse it.

Normal ingestion generates report summaries for newly created report rows. Prediction reads the saved summary.

### Company Overview Memory

Model: `ai_chat.CompanyAnalysisSummary`

Meaning: shared stock memory. This is not user-specific.

```json
{
  "baseline_memory": {
    "baseline_company_overview": "...",
    "baseline_business_model": "...",
    "baseline_investment_profile": {
      "company_type": "mega_cap_ai_semiconductor",
      "size_bucket": "mega_cap",
      "style": "growth_quality",
      "sector_theme": ["AI infrastructure", "GPUs"],
      "cyclicality": "medium",
      "risk_profile": "premium valuation and high expectations"
    },
    "baseline_business_keywords": ["..."],
    "baseline_geography_keywords": ["..."],
    "baseline_risk_keywords": ["..."],
    "baseline_what_moves_stock": ["..."],
    "baseline_key_risk_reward_drivers": ["..."],
    "baseline_sector_sensitivity": "..."
  },
  "rolling_memory": {
    "rolling_thesis_summary": "...",
    "rolling_thesis_state": "...",
    "rolling_what_changed": ["..."],
    "rolling_new_catalysts": ["..."],
    "rolling_new_risks": ["..."],
    "rolling_most_relevant_evidence": ["..."],
    "latest_material_company_events": ["..."],
    "latest_material_macro_events": ["..."],
    "latest_causal_analysis": ["..."]
  }
}
```

### Company Overview Versions

Model: `ai_chat.CompanyAnalysisSummaryVersion`

Meaning: audit/history table for `CompanyAnalysisSummary` changes.

Used to:
- Debug what changed.
- See older overview/thesis versions.
- Avoid losing prior AI-generated memory.

### Scenario Memory

Model: `ai_chat.CompanyScenarioSummary`

Meaning: reusable bull/base/bear scenario memory for one stock.

```json
{
  "ticker": "EVO",
  "generated_at": "...",
  "source_window": {
    "start": "...",
    "end": "..."
  },
  "bull_case": {
    "summary": "...",
    "drivers": ["..."],
    "valuation_view": "..."
  },
  "base_case": {
    "summary": "...",
    "drivers": ["..."],
    "valuation_view": "..."
  },
  "bear_case": {
    "summary": "...",
    "drivers": ["..."],
    "valuation_view": "..."
  },
  "key_variables": ["revenue growth", "EBIT margin"],
  "watch_triggers": ["..."]
}
```

### User-Specific Stock Memory

Model: `ai_chat.UserStockDecisionContext`

Meaning: per-user, per-stock prediction memory.

```json
{
  "user": "...",
  "company": "...",
  "previous_decision_or_action": "...",
  "previous_thesis_summary": "...",
  "latest_supporting_news": "...",
  "latest_report_summary_text": "...",
  "latest_insider_summary": "...",
  "latest_global_summary": "...",
  "thesis_state": "...",
  "context_score_adjustment": "..."
}
```

## LLM Prediction Context

Prediction AI receives one packet per stock:

```json
{
  "ticker": "EVO",
  "current_position": {
    "shares": "...",
    "allocation_pct": "...",
    "unrealized_pct": "..."
  },
  "market_context": {
    "latest_price": "...",
    "return_1d": "...",
    "return_1w": "...",
    "return_1m": "...",
    "return_3m": "...",
    "valuation": {}
  },
  "fresh_events": {
    "latest_company_news": [],
    "important_company_news": [],
    "latest_report": {},
    "insider_trades": [],
    "relevant_global_news": []
  },
  "fundamental_snapshot": {
    "latest_report_date": "...",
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
    "red_flags": ["..."]
  },
  "scenario_memory": {
    "generated_at": "...",
    "bull_case": {},
    "base_case": {},
    "bear_case": {},
    "key_variables": ["..."],
    "watch_triggers": ["..."]
  },
  "static_overview": {
    "what_company_does": "...",
    "business_model": "...",
    "business_keywords": ["..."],
    "geography_keywords": ["..."],
    "risk_keywords": ["..."],
    "what_usually_moves_stock": ["..."],
    "sector_sensitivity": "..."
  },
  "previous_stock_memory": {
    "last_action": "...",
    "last_prediction_summary": "...",
    "thesis_state": "...",
    "what_changed_last_time": "..."
  }
}
```

The full prediction context also includes:

```json
{
  "portfolio": {
    "available_cash": "...",
    "total_value": "...",
    "currency": "...",
    "current_holdings": [],
    "constraints": {
      "whole_share_only": true,
      "reserve_cash_required": "...",
      "max_single_position_pct": "..."
    }
  },
  "stocks": [],
  "previous_prediction_thesis": {
    "last_action": "...",
    "summary": "...",
    "portfolio_watch_triggers": ["..."]
  }
}
```

## LLM Prediction Output

```json
{
  "recommendation": {
    "action_type": "hold",
    "actions": [
      {
        "ticker": "EVO",
        "action": "hold"
      }
    ],
    "summary": "...",
    "why_this_action": "...",
    "why_not_the_alternatives": "...",
    "key_evidence": ["..."],
    "main_risk": "...",
    "what_would_change_my_view": ["..."]
  },
  "cross_stock_comparison": {
    "best_risk_reward": "...",
    "strongest_fundamentals": "...",
    "most_speculative": "...",
    "most_overvalued": "...",
    "most_near_term_catalyst": "...",
    "ranking": [
      {
        "ticker": "EVO",
        "rank": 1,
        "reason": "..."
      }
    ]
  },
  "new_prediction_thesis": {
    "state": "...",
    "summary": "...",
    "portfolio_watch_triggers": ["..."]
  },
  "per_stock_thesis_updates": [
    {
      "ticker": "EVO",
      "state": "...",
      "summary": "...",
      "watch_triggers": ["..."]
    }
  ]
}
```

## Hot Prediction Path

On prediction click, the active runtime path is:

1. `ai_chat/services/prediction_ai/service.py`
2. `ai_chat/services/prediction_ai/context.py`
3. `ai_chat/services/prediction_ai/inputs/numbers.py`
4. `ai_chat/services/prediction_ai/inputs/overview.py`
5. `ai_chat/services/prediction_ai/inputs/company_news.py`
6. `ai_chat/services/prediction_ai/inputs/reports.py`
7. `ai_chat/services/prediction_ai/inputs/insider_trades.py`
8. `ai_chat/services/prediction_ai/inputs/global_news.py`
9. `ai_chat/services/prediction_ai/llm.py`
10. `ai_chat/services/prediction_ai/enforce.py`
11. `ai_chat/services/prediction_ai/store.py`
12. `ai_chat/services/prediction_ai/render.py`

The prediction click checks company intelligence freshness before building the final LLM context. If `Company.last_intelligence_check_at` is recent, it uses saved DB rows and skips external company/news/report fetching.

## Compatibility Files

These files exist so older imports keep working. They should not become the main implementation center again.

- `ai_chat/services/assistant.py`: old public import path for stock/home/prediction AI entrypoints.
- `ai_chat/services/openai_client.py`: OpenAI wrapper import path used by current services.
- `ai_chat/services/stock_memory.py`: old user-stock-memory import path.

New logic should live in the product-specific AI folders, not in compatibility files.

## Where To Start Reading This Code

1. `ai_chat/README_AI.md`
2. `ai_chat/services/prediction_ai/service.py`
3. `ai_chat/services/prediction_ai/context.py`
4. `ai_chat/services/prediction_ai/llm.py`
5. `ai_chat/services/prediction_ai/enforce.py`
6. `ai_chat/services/prediction_ai/inputs/overview.py`
7. `news/company_intelligence/refresh.py`
8. `news/company_intelligence/storage.py`
9. `ai_chat/services/stock_overview_ai/service.py`
10. `ai_chat/services/report_summary_ai/service.py`
11. `ai_chat/services/stock_scenario_ai/service.py`
12. `ai_chat/services/stock_ai/service.py`
13. `ai_chat/services/home_ai/service.py`
