# AI Dataflow Visuals

Last updated: 2026-05-10

These diagrams describe the current Django stock-analysis AI flow. Keep this
file updated when storage fields, prediction context, or company intelligence
runtime paths change.

## Color Key

- Purple: user-facing UI
- Blue: Django backend code
- Green: stored database/cache model
- Yellow: LLM/summarization step
- Red: failure/risk path
- Gray: external/source input

## 1. Storage / Database

```mermaid
flowchart TD
    DB["AI and portfolio storage"]

    DB --> MARKET["Market snapshots"]
    MARKET --> PRICE["StoredPriceBar"]
    MARKET --> METRIC["StoredMetricSnapshot"]
    MARKET --> STOCKAI["StockAISummary"]

    DB --> INTEL["Company intelligence rows"]
    INTEL --> CII["CompanyIntelligenceItem"]
    CII --> RAW["Raw fields: company, category, title, url, source, form_label, item_date"]
    CII --> ITEMAI["Reusable AI fields: ai_summary, ai_why_it_matters, ai_direction, ai_horizon_relevance"]
    CII --> REPORTAI["Report fields: report_excerpt, report_summary, report_summary_schema_version"]

    DB --> GLOBAL["Global intelligence"]
    GLOBAL --> GII["GlobalIntelligenceItem"]

    DB --> OVERVIEW["Shared company memory"]
    OVERVIEW --> CAS["CompanyAnalysisSummary"]
    CAS --> BASELINE["Baseline: overview, business model, keywords, drivers, risks, sector sensitivity"]
    CAS --> ROLLING["Rolling: thesis, what changed, catalysts, risks, evidence, causal analysis"]
    OVERVIEW --> CASV["CompanyAnalysisSummaryVersion"]

    DB --> SCENARIO["Scenario memory"]
    SCENARIO --> CSS["CompanyScenarioSummary"]
    CSS --> CASES["Bull / base / bear cases, key variables, watch triggers"]

    DB --> USERMEM["User-specific memory"]
    USERMEM --> USDC["UserStockDecisionContext"]

    DB --> PORTFOLIO["Paper portfolio"]
    PORTFOLIO --> PP["PaperPortfolio"]
    PORTFOLIO --> POS["PaperPosition"]
    PORTFOLIO --> TX["PaperTransaction"]

    classDef ui fill:#ebe6ff,stroke:#6650b8,color:#111827
    classDef backend fill:#e8f2ff,stroke:#2f5b9a,color:#111827
    classDef store fill:#e6f6eb,stroke:#197a48,color:#111827
    classDef llm fill:#fff3cd,stroke:#b7791f,color:#111827
    classDef warn fill:#ffe2e2,stroke:#c53030,color:#111827
    classDef source fill:#f0f2f4,stroke:#6b7280,color:#111827

    class PRICE,METRIC,STOCKAI,CII,GII,CAS,CASV,CSS,USDC,PP,POS,TX store
    class MARKET,INTEL,GLOBAL,OVERVIEW,SCENARIO,USERMEM,PORTFOLIO backend
    class RAW,ITEMAI,REPORTAI,BASELINE,ROLLING,CASES source
```

## 2. Company Intelligence Refresh

```mermaid
flowchart LR
    START["refresh_company_intelligence(company)"] --> CHECK["Check last_intelligence_check_at"]
    CHECK -->|recent| DBONLY["Use stored DB rows"]
    CHECK -->|stale or forced| FETCH["Fetch external sources"]

    FETCH --> PROFILE["Profile / metrics"]
    FETCH --> SITE["Company website news/reports"]
    FETCH --> SEC["SEC filings"]
    FETCH --> PDMR["FI / PDMR insider feeds"]

    PROFILE --> METRICS["StoredMetricSnapshot"]
    SITE --> STORE["Create new CompanyIntelligenceItem rows"]
    SEC --> STORE
    PDMR --> STORE

    STORE --> DEDUPE["Skip existing URLs"]
    DEDUPE --> NEWSAI["Summarize new news rows"]
    DEDUPE --> REPORTAI["Extract and summarize new report rows"]
    DEDUPE --> INSIDER["Shape insider summary fields"]

    NEWSAI --> CII["CompanyIntelligenceItem"]
    REPORTAI --> CII
    INSIDER --> CII
    CII --> DONE["Mark last_intelligence_check_at"]

    classDef backend fill:#e8f2ff,stroke:#2f5b9a,color:#111827
    classDef store fill:#e6f6eb,stroke:#197a48,color:#111827
    classDef llm fill:#fff3cd,stroke:#b7791f,color:#111827
    classDef source fill:#f0f2f4,stroke:#6b7280,color:#111827

    class START,CHECK,DBONLY,FETCH,DEDUPE,INSIDER,DONE backend
    class PROFILE,SITE,SEC,PDMR source
    class NEWSAI,REPORTAI llm
    class METRICS,STORE,CII store
```

## 3. Prediction AI Flow

```mermaid
flowchart LR
    CLICK["User clicks Prediction"] --> SERVICE["prediction_ai/service.py"]
    SERVICE --> CONTEXT["Build prediction context"]

    CONTEXT --> PORTFOLIO["Portfolio: cash, holdings, transactions"]
    CONTEXT --> STOCKS["Stock packets"]
    STOCKS --> POSITION["current_position"]
    STOCKS --> MARKET["market_context"]
    STOCKS --> FRESH["fresh_events"]
    STOCKS --> FUNDAMENTAL["fundamental_snapshot"]
    STOCKS --> SCENARIO["scenario_memory"]
    STOCKS --> OVERVIEW["static_overview"]
    STOCKS --> PREVIOUS["previous_stock_memory"]

    CONTEXT --> CONSTRAINTS["Build hard constraints"]
    CONSTRAINTS --> LLMCTX["Final LLM context JSON"]
    PORTFOLIO --> LLMCTX
    STOCKS --> LLMCTX

    LLMCTX --> LLM["prediction_ai/llm.py: LLM chooses direction"]
    LLM --> ENFORCE["prediction_ai/enforce.py: validate and size"]
    ENFORCE --> STORE["prediction_ai/store.py: update user memory"]
    STORE --> RENDER["prediction_ai/render.py: response payload"]
    RENDER --> RESPONSE["Shown in browser"]

    LLM -. failure .-> FAIL["Return clear failed response"]
    CONTEXT -. failure .-> FAIL
    ENFORCE -. failure .-> FAIL
    STORE -. failure .-> FAIL

    classDef ui fill:#ebe6ff,stroke:#6650b8,color:#111827
    classDef backend fill:#e8f2ff,stroke:#2f5b9a,color:#111827
    classDef llm fill:#fff3cd,stroke:#b7791f,color:#111827
    classDef warn fill:#ffe2e2,stroke:#c53030,color:#111827

    class CLICK,RESPONSE ui
    class SERVICE,CONTEXT,PORTFOLIO,STOCKS,POSITION,MARKET,FRESH,FUNDAMENTAL,SCENARIO,OVERVIEW,PREVIOUS,CONSTRAINTS,LLMCTX,ENFORCE,STORE,RENDER backend
    class LLM llm
    class FAIL warn
```

## 4. AI Prompt Flow

```mermaid
flowchart TD
    MD["prompt_text/*.md"] --> PROMPTS["prompts.py loader adapter"]
    PROMPTS --> MESSAGES["LLM messages"]
    PY["Python schema / response_format"] --> MESSAGES
    CTX["Dynamic context JSON"] --> MESSAGES
    MESSAGES --> LLM["OpenAI chat completion"]
    LLM --> PARSE["Parse strict JSON or text response"]

    classDef backend fill:#e8f2ff,stroke:#2f5b9a,color:#111827
    classDef llm fill:#fff3cd,stroke:#b7791f,color:#111827
    classDef source fill:#f0f2f4,stroke:#6b7280,color:#111827

    class MD,CTX source
    class PROMPTS,PY,MESSAGES,PARSE backend
    class LLM llm
```
