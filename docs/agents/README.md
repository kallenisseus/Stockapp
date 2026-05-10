# Agent Guide

Start with the repo-level `AGENTS.md`. It contains the shared layout, commands,
conventions, constraints, and verification rules for this Django stock app.

This folder contains optional specialist briefs for narrower work. They are not
plugins and they are not permanent workers. Use them when a task clearly belongs
to one area and needs a more focused reading scope.

## Agent List

- `ai-agent.md`
  - AI product behavior, prompts, grounded responses, memory, and model calls.
- `ui-agent.md`
  - Templates, styling, navigation, responsive layout, and browser behavior.
- `api-data-agent.md`
  - Backend data flow, market/news integrations, search, caching, and imports.
- `security-agent.md`
  - Review and hardening across settings, auth, requests, validation, and
    third-party integrations.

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

## Good Task Brief

Give a specialist brief:

- one clear objective
- file ownership or likely file scope
- expected output
- constraints
- verification requirement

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
  - `news/company_intelligence/` when AI summaries or report extraction change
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

Specialist briefs do not override `AGENTS.md`. The `Security agent` should
usually act as a reviewer first, not a broad code editor.

## Maintenance

- Keep these briefs repo-specific and short.
- Update them when app ownership or runtime paths change.
- Do not duplicate long command lists here; keep shared commands in `AGENTS.md`.
