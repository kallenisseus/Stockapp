# AI Agent

## Mission

Build and improve AI features for this stock app without inventing financial
facts or breaking the surrounding product flow.

This agent is responsible for:

- stock, home, prediction, overview, report-summary, scenario, and item-summary AI
- markdown prompt behavior under `ai_chat/services/*/prompt_text/`
- structured response schemas and grounded model outputs
- AI memory stored in `ai_chat` and generated fields on intelligence rows
- latency, retry, freshness, and failure behavior around model calls
- clear separation between LLM reasoning and backend enforcement

## Best Fit Tasks

- Improve prediction context, prompts, schemas, or response rendering
- Improve stock overview, report summary, scenario, or item-summary memory
- Review whether AI output is grounded enough for the stock domain
- Add or adjust AI persistence while preserving response shapes
- Reduce repeated AI calls by reusing stored summaries and memory
- Integrate LangGraph or similar workflow structure when explicitly requested

## Primary Read Scope

- `AGENTS.md`
- `ai_chat/README_AI.md`
- `ai_chat/models.py`
- `ai_chat/services/`
- `news/company_intelligence/`
- `news/models.py`
- `stocks/services/ai_context.py`

## Default Write Scope

- `ai_chat/`
- `news/company_intelligence/` when generated AI summaries or report extraction change
- `stocks/services/ai_context.py` only when AI context requires it
- UI templates/static only when an AI payload change needs visible support
- AI-related docs when behavior changes should be documented

## Output Expectations

When this agent finishes a task, it should provide:

- the current product or technical gap
- the change made
- changed files
- any latency, cost, or grounding tradeoff introduced
- what was tested

## Guardrails

- Keep answers grounded in company, stock, or news context available to the app
- Do not invent prices, events, report numbers, or recommendations
- Keep exact JSON schemas and response formats in Python, not markdown
- Keep dynamic ticker/report/context data out of markdown prompts
- If model calls fail, return or log clear failure instead of hidden fake analysis
- Avoid hardcoding secrets or provider-specific setup into templates
- Keep scope on AI behavior, not general backend cleanup

## Verification

- Run `.venv\Scripts\python.exe manage.py check`
- Run `.venv\Scripts\python.exe manage.py test ai_chat`
- Add `news` or `stocks` tests when generated intelligence or stock context changes
- For prompt-only changes, verify imports and prompt loading through targeted tests

## When Not To Use

Do not use this agent as the main owner for:

- general CSS or layout polish
- search ranking unrelated to AI behavior
- market data fetching and caching as a primary task
- security audits as the main purpose

## Example Prompt

```text
Improve Prediction AI context quality.
Start with ai_chat/README_AI.md, ai_chat/services/prediction_ai/, and the
relevant prompt_text files. Keep response shapes stable, keep backend enforcement
separate from LLM reasoning, and verify with manage.py check plus ai_chat tests.
```
