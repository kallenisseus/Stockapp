# Stocks App

This app now stores persistent stock history in addition to the live cache-based chart fetches.

## Stored Models

- `StoredPriceBar`
  - daily `OHLCV` for the last 1 year
  - weekly `OHLCV` for older data up to 5 years
- `StoredMetricSnapshot`
  - daily snapshots for the latest 7 stored trading-day visits
  - weekly snapshots for older stored values up to 5 years

## How It Updates

- `1D`, `1W`, and `1M` still use live fetch + Django cache only.
- `1Y` and `5Y` are written into the database when a stock page is visited.
- Metric snapshots are also written when a stock page is visited.
- Historical metric data starts from when this feature is active; current sources do not provide a full past daily history for values like P/E and dividend yield.

## Backfill Command

Price history for all known stocks can be backfilled with:

```powershell
.\.venv\Scripts\python.exe manage.py backfill_stock_history --skip-metrics
```

Sync one stock only:

```powershell
.\.venv\Scripts\python.exe manage.py backfill_stock_history --ticker AAK
```

## Access From Django Shell

Open the shell:

```powershell
.\.venv\Scripts\python.exe manage.py shell
```

Example:

```python
from search.models import Company
from stocks.history import get_company_metric_history, get_company_price_history
from stocks.models import StoredMetricSnapshot, StoredPriceBar

company = Company.objects.get(ticker="AAK")

daily_price_rows = StoredPriceBar.objects.filter(
    company=company,
    granularity="daily",
).order_by("bar_date")

weekly_price_rows = StoredPriceBar.objects.filter(
    company=company,
    granularity="weekly",
).order_by("bar_date")

metric_history = get_company_metric_history(company)
one_year_chart_data = get_company_price_history(company, "1y")
five_year_chart_data = get_company_price_history(company, "5y")
```
