# Agent Guide

This folder defines reusable specialist briefs for this repository.

They are not plugins and they are not permanent background workers. They are
project-specific role descriptions we can use when we want to delegate a task
to a focused Codex sub-agent.

## Why These Agents Exist

This Django stock app naturally splits into four work areas:

- `AI`
  - `ai_chat/`, company Q&A, summaries, grounded answers, model integration.
- `UI`
  - shared templates, app templates, CSS, JS, layout, chart and search UX.
- `API/Data`
  - company import, search/query behavior, market data, caching, scraping,
    JSON responses, backend integrations.
- `Security`
  - auth boundaries, settings, secret handling, validation, external request
    safety, review.

Using these roles keeps tasks tighter, lowers context switching, and makes it
easier to review changes.

## Agent List

- `ai-agent.md`
  - Focused on AI product behavior, prompt quality, grounded responses, and
    model integration.
- `ui-agent.md`
  - Focused on templates, styling, navigation, responsiveness, and browser
    behavior.
- `api-data-agent.md`
  - Focused on backend data flow, market/news integrations, search, caching,
    and import pipelines.
- `security-agent.md`
  - Focused on review and hardening across settings, auth, requests, validation,
    and third-party integrations.

## Recommended Usage

Use these as specialist roles when the task is clearly scoped.

- Use the `AI agent` when the problem is about chat behavior, company/news
  summaries, prompt design, grounded responses, or AI feature integration.
- Use the `UI agent` when the problem is about layout, styling, responsive
  behavior, page clarity, template structure, or browser-side interaction.
- Use the `API/Data agent` when the problem is about company records, stock
  charts, cached market data, search results, scraping, or backend endpoints.
- Use the `Security agent` when you want a review, risk analysis, or a focused
  hardening pass.

## Good Delegation Pattern

Give the agent:

- one clear objective
- file ownership or likely file scope
- expected output
- constraints

Example:

```text
Improve the stock detail backend for reliability.
Focus on stocks/views.py and stockapp/context_processors.py.
Find why external market data failures leave the page in a weak state.
Implement the smallest safe fix, keep the response shape stable, and report
changed files plus any cache tradeoffs.
```

## File Ownership Guidance

To reduce overlap when multiple agents work in parallel, prefer these default
write scopes:

- `AI agent`
  - `ai_chat/`
  - `stocks/templates/stocks/stock_detail.html` when the AI panel changes
  - supporting docs for AI behavior
- `UI agent`
  - `templates/`
  - app `templates/`
  - `static/`
  - view files only when the rendered payload needs small UI support
- `API/Data agent`
  - `search/`
  - `stocks/`
  - `news/`
  - `stockapp/context_processors.py`
  - related migrations and management commands
- `Security agent`
  - review-first across the whole repo
  - if edits are needed, prefer tightly scoped hardening patches

## Important Rule

The `Security agent` should usually act as a reviewer first, not a broad code
editor. That keeps risk work careful and easier to verify.

## Notes

- These briefs are intentionally repo-specific.
- The AI surface is still light right now, so the `AI agent` is mainly for
  implementing or improving the next layer of chat and summary features.
- If the app structure changes, update these files so the agent roles stay
  accurate.
