# News App

This app is now responsible for company intelligence on the stock detail page.

It combines three source types:

- official company website discovery and scraping
- SEC filing endpoints for companies that exist in SEC ticker data
- `yfinance` profile data for metrics such as P/E, market cap, and dividend yield

## What It Fetches

- quarterly, half-year, annual, and report-like links
- official company updates and press-release style items
- SEC filings such as `10-Q`, `10-K`, `8-K`, and `Form 4`
- insider-trading style signals through SEC `Form 4` when available
- key market metrics like trailing P/E, forward P/E, price/book, market cap, dividend yield, beta, and 52-week levels

## Main Files

- `news/services.py`
  - main fetcher and cache layer
- `news/management/commands/fetch_company_intelligence.py`
  - terminal command for fetching one company
- `stocks/views.py`
  - attaches `company_intelligence` to the stock detail page
- `stocks/templates/stocks/stock_detail.html`
  - renders reports, updates, insider items, and metrics

## Main External Sources

- official company websites
- `https://www.sec.gov/files/company_tickers.json`
- `https://data.sec.gov/submissions/CIK##########.json`

## Command

Run this from the project root:

```powershell
.\.venv\Scripts\python.exe manage.py fetch_company_intelligence AAK
```

## Notes

- Website discovery currently prefers `Company.website` first, then falls back to the `website` field from `yfinance` profile data.
- The page fetch is cached to keep repeat stock-page loads reasonable.
- Non-US companies may have no SEC data, so insider and filing sections can be empty even when official website items exist.
