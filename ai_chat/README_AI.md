# AI Architecture

This project has five AI areas. The folder names match the product concepts so the runtime path is easier to follow.

## AI Modes

### 1. Stock AI

Location: `ai_chat/services/stock_ai/`

Purpose: answer questions about one stock page.

Flow:
1. `context.py` gathers the stock context.
2. `prompts.py` defines the stock-chat prompt.
3. `service.py` calls the LLM.
4. `render.py` returns the response payload.
5. `store.py` documents that stock chat currently does not write memory.

### 2. Home AI

Location: `ai_chat/services/home_ai/`

Purpose: answer general homepage/watchlist questions.

Flow:
1. `context.py` gathers homepage/watchlist context.
2. `prompts.py` defines the home-chat prompt.
3. `service.py` calls the LLM.
4. `render.py` returns the response payload.

### 3. Prediction AI

Location: `ai_chat/services/prediction_ai/`

Purpose: choose the best next paper-portfolio move.

Main reading path:
1. `service.py` is the full story: build context -> call LLM -> enforce -> store -> render.
2. `context.py` combines portfolio state, stock packets, memory, and constraints.
3. `llm.py` contains the prediction schema, prompt call, and JSON parsing.
4. `enforce.py` only applies hard rules: whole shares, reserve cash, concentration, impossible actions.
5. `store.py` saves user stock memory after the enforced result.
6. `render.py` shapes the frontend/chat response.

Prediction inputs live under `prediction_ai/inputs/`:
- `numbers.py`: latest price, performance, valuation, portfolio state, positions, watchlist additions.
- `overview.py`: static stock overview memory and rolling evidence from Stock Overview AI.
- `company_news.py`: latest and important company news rows.
- `reports.py`: latest report summary fields.
- `insider_trades.py`: insider-trade rows.
- `global_news.py`: relevant macro/global evidence.

Prediction failure rule:
- If context building, LLM call, enforcement, or storage fails, the service returns a clear failure response.
- There is no hidden deterministic recommendation fallback.

### 4. Stock Overview AI

Location: `ai_chat/services/stock_overview_ai/`

Purpose: create reusable stock memory.

It writes `CompanyAnalysisSummary` and `CompanyAnalysisSummaryVersion` rows.

It stores two kinds of memory:
- Baseline: mostly static company overview, business model, keywords, usual drivers, risks, sector sensitivity.
- Rolling: updated thesis, what changed, catalysts, risks, relevant evidence, macro evidence, causal price windows.

Files:
- `service.py`: main create/update/load flow.
- `context.py`: fetches and shapes evidence before the LLM sees it.
- `prompts.py`: stock-overview prompts.
- `store.py`: version-row persistence and serialization for prediction.
- `constants.py`, `normalization.py`, `llm.py`: internal support files for strict schemas, payload cleanup, and structured LLM calls.

If Stock Overview AI fails, it raises/logs a clear failure. It does not save a fake deterministic company summary.

### 5. Report Summary AI

Location: `ai_chat/services/report_summary_ai/`

Purpose: read report/filing text and store compact structured summaries on `CompanyIntelligenceItem`.

Files:
- `service.py`: calls the LLM and normalizes the unsaved report summary payload.
- `prompts.py`: report-summary prompt and schema.
- `extract.py`: fetches PDF/HTML report text and extracts relevant lines.
- `store.py`: writes `report_excerpt`, `report_summary`, and `report_summary_generated_at`.

If Report Summary AI fails, it logs the failure and skips saving that row. It does not create a deterministic report summary.

## Static vs Fresh Data

Static stock overview:
- Built by Stock Overview AI.
- Reused across prediction calls.
- Stored in `CompanyAnalysisSummary.baseline_*` fields.

Fresh prediction data:
- Latest prices, valuation, momentum, and portfolio state.
- Latest company news, reports, insider trades, and macro/global evidence.
- Rolling stock overview fields if new evidence has been processed.

## What The LLM Does vs Backend

LLM responsibilities:
- Decide recommendation direction: hold, buy, sell, trim, rebalance.
- Explain why this action is better than alternatives.
- Select key evidence, main risk, and view-change triggers.

Backend responsibilities:
- Fetch and shape context.
- Enforce hard portfolio rules.
- Compute whole-share quantities.
- Store memory/audit fields.
- Render stable response payloads.

## Hot Prediction Path

On prediction click, the main active path is:

1. `prediction_ai/service.py`
2. `prediction_ai/context.py`
3. `prediction_ai/inputs/numbers.py`
4. `prediction_ai/inputs/overview.py`
5. `prediction_ai/inputs/company_news.py`
6. `prediction_ai/inputs/reports.py`
7. `prediction_ai/inputs/insider_trades.py`
8. `prediction_ai/inputs/global_news.py`
9. `prediction_ai/llm.py`
10. `prediction_ai/enforce.py`
11. `prediction_ai/store.py`
12. `prediction_ai/render.py`

The prediction click intentionally checks for fresh company intelligence before building the final LLM context.

## Compatibility Files

These are compatibility shims only, not active implementation centers:
- `ai_chat/services/assistant.py`
- `ai_chat/services/openai_client.py`
- `ai_chat/services/stock_memory.py`
- `news/company_intelligence/report_summaries.py`

## Where To Start Reading This Code

1. `ai_chat/README_AI.md`
2. `ai_chat/services/prediction_ai/service.py`
3. `ai_chat/services/prediction_ai/context.py`
4. `ai_chat/services/prediction_ai/llm.py`
5. `ai_chat/services/prediction_ai/enforce.py`
6. `ai_chat/services/prediction_ai/inputs/overview.py`
7. `ai_chat/services/stock_overview_ai/service.py`
8. `ai_chat/services/report_summary_ai/service.py`
9. `ai_chat/services/stock_ai/service.py`
10. `ai_chat/services/home_ai/service.py`
