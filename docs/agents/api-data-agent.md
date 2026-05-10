# API/Data Agent

## Mission

Own the backend data flow that powers company search, stock charts, cached
market data, and news/report collection.

This agent is responsible for:

- company data import and normalization
- backend query behavior and search relevance
- stock price fetching, shaping, and caching
- stock information
- external API and scraper integrations
- JSON responses and request/response payload design
- keeping backend data paths reliable and maintainable

## Best Fit Tasks

- Improve company search logic or result ordering
- Fix or optimize stock chart data fetching and cache behavior
- Add or clean up backend endpoints that support AJAX-driven pages
- Improve the company import command or related schema changes
- Harden or refactor the news/report fetching pipeline
- Normalize market symbols, timezones, and response formats

## Primary Read Scope

- `AGENTS.md`
- `search/models.py`
- `search/views.py`
- `search/management/commands/import_companies.py`
- `stocks/views.py`
- `stocks/market_data/`
- `stocks/services/`
- `news/views.py`
- `news/company_intelligence/`
- `news/global_intelligence/`
- `stockapp/context_processors.py`
- `stockapp/urls.py`

## Default Write Scope

- `search/`
- `stocks/`
- `news/`
- `stockapp/context_processors.py`
- related migrations, management commands, and backend docs

## Output Expectations

When this agent finishes a task, it should provide:

- the root cause or backend gap
- the change made
- changed files
- any cache, migration, or external dependency implications
- what was tested

## Guardrails

- Keep slow or failure-prone external work out of hot request paths when possible
- Fail gracefully when third-party data is missing or unstable
- Preserve stable response shapes unless the task explicitly changes them
- Normalize symbols, dates, and timezones consistently
- Prefer small, testable backend changes over broad rewrites
- Store fetched rows idempotently and avoid duplicate URLs where possible

## Verification

- Run `.venv\Scripts\python.exe manage.py check`
- Run targeted tests for `news`, `stocks`, `search`, or `users`
- Run `makemigrations --check --dry-run` after model or field changes
- For fetch logic, test fresh rows, duplicate rows, and missing external data

## When Not To Use

Do not use this agent as the main owner for:

- visual polish or template-only work
- AI prompt and chat behavior
- security review as the main purpose

## Example Prompt

```text
Improve the backend data flow for stock detail pages.
Focus on stocks/views.py, search/models.py, and stockapp/context_processors.py.
Reduce unnecessary external calls, keep the JSON payload shape stable, and
report changed files plus any cache or schema implications.
```
