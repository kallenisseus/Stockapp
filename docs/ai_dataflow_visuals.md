# AI Dataflow Visuals

These diagrams are the source-of-truth visuals for the current Django stock-analysis AI flow.

Use them in this order:

1. Storage / database
2. Stock page flow
3. Prediction AI flow
4. Supporting flows

## Color Key

- Purple: browser / user-facing UI
- Blue: Django backend code
- Green: stored database/cache model
- Yellow: LLM or summarization step
- Red: caveat, risk, or fallback
- Gray: external/source input

## 1. Storage / Database

```mermaid
flowchart TD
    DB[Prediction AI Storage / Database]

    DB --> MARKET[Market + stock snapshot storage]
    MARKET --> PRICE[StoredPriceBar]
    PRICE --> PRICE_FIELDS[Fields saved:
company
granularity
bar_date
open / high / low / close
volume
source_currency
fetched_at]

    MARKET --> METRICS[StoredMetricSnapshot]
    METRICS --> METRIC_FIELDS[Fields saved:
company
snapshot_kind
snapshot_date
trailing_pe / forward_pe
price_to_book
market_cap
enterprise_value
dividend_yield
beta
52w high / low
regular_market_volume]

    MARKET --> STOCKAI[StockAISummary]
    STOCKAI --> STOCKAI_FIELDS[Fields saved:
company
currency
summary_payload
summary_text
refreshed_at]

    DB --> INTEL[News / reports / intelligence storage]
    INTEL --> COMPANYINTEL[CompanyIntelligenceItem]
    COMPANYINTEL --> COMPANYINTEL_FIELDS[Fields saved:
company
category: reports / news / insider
title
url
source
form_label
item_date
report_excerpt
report_summary
report_summary_generated_at
first_seen_at / last_seen_at]

    INTEL --> GLOBALINTEL[GlobalIntelligenceItem]
    GLOBALINTEL --> GLOBALINTEL_FIELDS[Fields saved:
category: macro / sector / market
title
url
source
summary
impact_summary
item_date
first_seen_at / last_seen_at]

    DB --> COMPANYMEM[Shared company memory]
    COMPANYMEM --> CAS[CompanyAnalysisSummary]
    CAS --> CAS_FIELDS[Baseline fields:
baseline_company_overview
baseline_business_model
baseline_what_moves_stock
baseline_key_risk_reward_drivers
baseline_sector_sensitivity

Rolling fields:
rolling_thesis_summary
rolling_thesis_state
rolling_what_changed
rolling_new_catalysts
rolling_new_risks
rolling_most_relevant_evidence
latest_material_company_events
latest_material_macro_events
latest_causal_analysis]

    CAS --> CASV[CompanyAnalysisSummaryVersion]
    CASV --> CASV_FIELDS[Fields saved:
summary
version_number
version_kind
cutoff_start_date
cutoff_end_date
baseline_snapshot
rolling_snapshot
evidence_snapshot
raw_llm_response
parsed_payload
model_name
latency_ms]

    DB --> USERMEM[User-specific memory]
    USERMEM --> USDC[UserStockDecisionContext]
    USDC --> USDC_FIELDS[Fields saved:
user
company
baseline_thesis
latest_ai_summary
latest_company_news_summary
latest_insider_trades_summaries
latest_global_news_summaries
latest_decision_supporting_news
latest_report_summary
last_decision_type
last_decision_reason
thesis_state
thesis_evolution_summary
context_score_adjustment
is_baseline_ready]

    DB --> PORTFOLIO[Portfolio storage]
    PORTFOLIO --> PP[PaperPortfolio]
    PP --> PP_FIELDS[Fields saved:
user
currency
total_budget
available_cash]

    PP --> POS[PaperPosition]
    POS --> POS_FIELDS[Fields saved:
portfolio
company
quantity
average_cost
realized_pnl]

    PP --> TX[PaperTransaction]
    TX --> TX_FIELDS[Fields saved:
portfolio
company
transaction_type
quantity
price_per_share
total_amount
cash_delta
portfolio_currency
source_currency
reference_price_source
notes
executed_at]

    classDef ui fill:#ebe6ff,stroke:#6650b8,color:#111827
    classDef backend fill:#e8f2ff,stroke:#2f5b9a,color:#111827
    classDef store fill:#e6f6eb,stroke:#197a48,color:#111827
    classDef llm fill:#fff3cd,stroke:#b7791f,color:#111827
    classDef warn fill:#ffe2e2,stroke:#c53030,color:#111827
    classDef source fill:#f0f2f4,stroke:#6b7280,color:#111827

    class DB,PRICE,METRICS,STOCKAI,COMPANYINTEL,GLOBALINTEL,CAS,CASV,USDC,PP,POS,TX store
    class MARKET,INTEL,COMPANYMEM,USERMEM,PORTFOLIO backend
    class PRICE_FIELDS,METRIC_FIELDS,STOCKAI_FIELDS,COMPANYINTEL_FIELDS,GLOBALINTEL_FIELDS,CAS_FIELDS,CASV_FIELDS,USDC_FIELDS,PP_FIELDS,POS_FIELDS,TX_FIELDS source
```

## 2. Stock Page Flow

```mermaid
flowchart LR
    UI[Browser opens stock page] --> TEMPLATE[Django renders stock template]
    TEMPLATE --> JS[JavaScript enhances UI]

    JS --> INFO[Information and News container]
    INFO --> OVERVIEW[Overview category]
    INFO --> NEWS[News / reports / insider categories]
    INFO --> STOCKAI[Stock page AI]

    OVERVIEW --> PROFILE[Profile / overview fetch]
    NEWS --> INTEL_FETCH[Company intelligence fetch]
    STOCKAI --> STOCK_CONTEXT[Build stock AI context]

    PROFILE --> PRICE_STORE[(StoredPriceBar / StoredMetricSnapshot)]
    PROFILE --> STOCK_SUMMARY[(StockAISummary)]

    INTEL_FETCH --> COMPANY_INTEL[(CompanyIntelligenceItem)]
    COMPANY_INTEL --> REPORT_SUMMARY[report_summary if present]

    STOCK_CONTEXT --> PRICE_STORE
    STOCK_CONTEXT --> STOCK_SUMMARY
    STOCK_CONTEXT --> COMPANY_INTEL
    STOCK_CONTEXT --> COMPANY_MEMORY[(CompanyAnalysisSummary)]

    STOCK_CONTEXT --> STOCK_LLM[Stock page LLM answer]
    STOCK_LLM --> UI_RESPONSE[Response shown on stock page]

    classDef ui fill:#ebe6ff,stroke:#6650b8,color:#111827
    classDef backend fill:#e8f2ff,stroke:#2f5b9a,color:#111827
    classDef store fill:#e6f6eb,stroke:#197a48,color:#111827
    classDef llm fill:#fff3cd,stroke:#b7791f,color:#111827
    classDef source fill:#f0f2f4,stroke:#6b7280,color:#111827

    class UI,JS,INFO,UI_RESPONSE ui
    class TEMPLATE,OVERVIEW,NEWS,PROFILE,INTEL_FETCH,STOCK_CONTEXT backend
    class PRICE_STORE,STOCK_SUMMARY,COMPANY_INTEL,REPORT_SUMMARY,COMPANY_MEMORY store
    class STOCKAI,STOCK_LLM llm
```

## 3. Prediction AI Flow

```mermaid
flowchart LR
    CLICK[User clicks Prediction] --> SERVICE[prediction/service.py
build_home_prediction_answer]
    SERVICE --> CONTEXT[prediction/context.py
build_prediction_context]

    CONTEXT --> WATCHLIST[Watchlist universe
latest price / momentum / valuation]
    CONTEXT --> PORTFOLIO[Portfolio state
cash / positions / transactions]
    CONTEXT --> OVERVIEW[Static company overview memory
business / drivers / risks]
    CONTEXT --> EVIDENCE[Fresh company evidence
news / reports / filings / insider / macro]
    CONTEXT --> USERMEM[User stock memory
previous thesis / decision memory]

    WATCHLIST --> STOCK_STORES[(StockAISummary
StoredPriceBar
StoredMetricSnapshot)]
    PORTFOLIO --> PORTFOLIO_STORES[(PaperPortfolio
PaperPosition
PaperTransaction)]
    OVERVIEW --> COMPANY_STORES[(CompanyAnalysisSummary
CompanyAnalysisSummaryVersion)]
    EVIDENCE --> INTEL_STORES[(CompanyIntelligenceItem
GlobalIntelligenceItem
report_summary)]
    USERMEM --> USER_STORE[(UserStockDecisionContext)]

    WATCHLIST --> LLM_CONTEXT[Final prediction context JSON]
    PORTFOLIO --> LLM_CONTEXT
    OVERVIEW --> LLM_CONTEXT
    EVIDENCE --> LLM_CONTEXT
    USERMEM --> LLM_CONTEXT
    CONSTRAINTS[Portfolio constraints
reserve cash / whole shares / concentration] --> LLM_CONTEXT

    LLM_CONTEXT --> LLM[prediction/llm.py
LLM decides recommendation]
    LLM --> ENFORCE[prediction/enforce.py
validate and size action]
    ENFORCE --> STORE[prediction/store.py
update memory]
    STORE --> USER_STORE
    ENFORCE --> RENDER[prediction/render.py
final payload + text]
    RENDER --> RESPONSE[Prediction shown in browser]

    LLM -. if LLM fails .-> FALLBACK[Fallback plan
usually preserve / hold]
    FALLBACK --> ENFORCE

    classDef ui fill:#ebe6ff,stroke:#6650b8,color:#111827
    classDef backend fill:#e8f2ff,stroke:#2f5b9a,color:#111827
    classDef store fill:#e6f6eb,stroke:#197a48,color:#111827
    classDef llm fill:#fff3cd,stroke:#b7791f,color:#111827
    classDef warn fill:#ffe2e2,stroke:#c53030,color:#111827

    class CLICK,RESPONSE ui
    class SERVICE,CONTEXT,WATCHLIST,PORTFOLIO,OVERVIEW,EVIDENCE,USERMEM,CONSTRAINTS,LLM_CONTEXT,ENFORCE,STORE,RENDER backend
    class STOCK_STORES,PORTFOLIO_STORES,COMPANY_STORES,INTEL_STORES,USER_STORE store
    class LLM llm
    class FALLBACK warn
```

## 4. Supporting Flows

```mermaid
flowchart TD
    A[Company intelligence refresh] --> B[External sources]
    B --> B1[profile / metrics]
    B --> B2[company website reports/news]
    B --> B3[SEC filings]
    B --> B4[FI insider feeds]

    B1 --> C[(StoredMetricSnapshot)]
    B2 --> D[(CompanyIntelligenceItem)]
    B3 --> D
    B4 --> D

    D --> E[Report summary pass]
    E --> F[Download PDF/HTML]
    F --> G[Extract report text]
    G --> H[LLM report summary or deterministic fallback]
    H --> I[(CompanyIntelligenceItem.report_summary)]

    D --> J[Company analysis context]
    I --> J
    J --> K[Company-analysis LLM or fallback]
    K --> L[(CompanyAnalysisSummary)]
    L --> M[(CompanyAnalysisSummaryVersion)]

    HOT[Prediction hot path] --> HOT1[Current: can refresh company intelligence]
    HOT1 --> HOT2[Can improve freshness]
    HOT1 --> HOT3[Can make prediction slow]
    HOT3 --> HOT4[Better future: summarize only missing/changed reports or move summary work to background job]

    classDef backend fill:#e8f2ff,stroke:#2f5b9a,color:#111827
    classDef store fill:#e6f6eb,stroke:#197a48,color:#111827
    classDef llm fill:#fff3cd,stroke:#b7791f,color:#111827
    classDef warn fill:#ffe2e2,stroke:#c53030,color:#111827
    classDef source fill:#f0f2f4,stroke:#6b7280,color:#111827

    class A,J,HOT,HOT1,HOT2,HOT4 backend
    class B,B1,B2,B3,B4,F,G source
    class C,D,I,L,M store
    class E,H,K llm
    class HOT3 warn
```
