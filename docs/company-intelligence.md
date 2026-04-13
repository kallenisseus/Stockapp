# Company Intelligence

This project now has a stock-page intelligence pipeline that combines:

- official company website discovery and scraping
- SEC filing endpoints for US-listed companies
- `yfinance` profile fields for market metrics such as P/E and market cap

## Main Sources

- Company website
  - discovered from `Company.website` when available
  - otherwise discovered from `yfinance` profile data
- SEC ticker map
  - `https://www.sec.gov/files/company_tickers.json`
- SEC submissions feed
  - `https://data.sec.gov/submissions/CIK##########.json`

## What It Pulls

- quarterly, half-year, annual, and report-like links from official company pages
- official company news and press-release style links
- SEC filings such as `10-Q`, `10-K`, `8-K`, and `4`
- insider activity signals through SEC `Form 4` filings when available
- key market metrics such as trailing P/E, forward P/E, price/book, market cap, dividend yield, beta, and 52-week high/low

## Main Code Paths

- `news/services.py`
  - main intelligence fetcher and source integration logic
- `stocks/views.py`
  - attaches `company_intelligence` to the stock detail page
- `stocks/templates/stocks/stock_detail.html`
  - renders reports, official updates, insider items, and metrics

## Command Line

Fetch one company from the terminal:

```powershell
.\.venv\Scripts\python.exe manage.py fetch_company_intelligence AAK
```
