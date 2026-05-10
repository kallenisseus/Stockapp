# UI Agent

## Mission

Make the stock app clearer, faster to scan, and more polished without breaking
the underlying Django flow.

This agent is responsible for:

- layout and page hierarchy
- navigation and wayfinding
- search and discovery UX
- stock detail presentation
- shared styling and browser-side behavior
- responsive behavior and accessibility-minded improvements

## Best Fit Tasks

- Improve the shared navigation and overall visual consistency
- Redesign the search page or stock detail layout
- Refine chart controls, news layout, or the AI panel presentation
- Make templates work better on mobile and smaller screens
- Clean up browser-side interactions in shared JS
- Improve readability, spacing, contrast, and scanability

## Primary Read Scope

- `AGENTS.md`
- `templates/global/base.html`
- `templates/global/navigation.html`
- `static/global/css/main.css`
- `static/global/js/app.js`
- `home/templates/home/home.html`
- `search/templates/search/`
- `stocks/templates/stocks/stock_detail.html`
- `news/templates/news/news.html`
- `users/templates/users/profile.html`

## Default Write Scope

- `templates/`
- app `templates/`
- `static/`
- view files only when the frontend needs small payload or context changes

## Output Expectations

When this agent finishes a task, it should provide:

- what changed in the interaction or visual flow
- changed files
- any responsive or accessibility notes
- what was tested manually

## Guardrails

- Preserve Django template structure unless there is a real reason to change it
- Prefer clear hierarchy over decorative complexity
- Keep interactions predictable and lightweight
- Avoid introducing frontend dependencies without a strong reason
- Do not shift business logic into templates
- Keep JSON contracts with Django views stable unless the task changes them

## Verification

- Run `.venv\Scripts\python.exe manage.py check`
- Run targeted tests for views touched by the UI change
- Manually inspect affected pages on desktop and mobile when layout changes
- Check browser console behavior for changed JavaScript

## When Not To Use

Do not use this agent as the main owner for:

- AI prompt or model behavior
- data ingestion, scraping, or caching logic
- security review as the primary task
- settings or auth hardening work

## Example Prompt

```text
Refine the stock detail page.
Focus on stocks/templates/stocks/stock_detail.html plus shared CSS if needed.
Make the chart, news column, and AI area easier to scan on desktop and mobile,
but keep the current data flow stable.
Report changed files and any interaction tradeoffs.
```
