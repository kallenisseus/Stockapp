# Agent Instructions

Use this file before making code changes in this repository. Keep work scoped,
preserve existing behavior unless the task explicitly changes it, and verify the
smallest relevant surface before handing back.

## Repo Layout

- `stockapp/`: Django project settings, URLs, shared configuration.
- `ai_chat/`: AI services, AI memory models, prompts, prediction flow, tests.
- `ai_chat/services/*/prompt_text/`: editable markdown instructions for LLM behavior.
- `news/`: company/global intelligence fetching, report/news storage, news views.
- `search/`: company model, search pages, company metadata.
- `stocks/`: stock detail pages, market data, chart/context services.
- `users/`: profiles, watchlists, paper portfolio, transactions.
- `templates/` and `static/`: shared Django templates, CSS, and browser JS.
- `docs/`: architecture notes, AI dataflow notes, specialist agent briefs.

## Useful Commands

Use the project virtual environment on Windows:

```powershell
.venv\Scripts\python.exe manage.py check
.venv\Scripts\python.exe manage.py test ai_chat
.venv\Scripts\python.exe manage.py test news stocks users search
.venv\Scripts\python.exe manage.py makemigrations --check --dry-run
.venv\Scripts\python.exe manage.py migrate
.venv\Scripts\python.exe manage.py runserver
```

Run targeted tests for the app you touched first. Broaden to related apps when a
change crosses model, service, view, or frontend boundaries.

## Project Conventions

- Keep Django as the source of truth. Browser JS calls JSON endpoints; it does
  not talk to the database directly.
- Keep AI modes separated: `stock_ai`, `home_ai`, `prediction_ai`,
  `stock_overview_ai`, `report_summary_ai`, `stock_scenario_ai`,
  `intelligence_item_ai`.
- Keep LLM behavior instructions in markdown under `prompt_text/`. Keep schemas,
  response formats, dynamic context JSON, and enforcement logic in Python.
- Prediction flow should stay easy to read: build context, call LLM, enforce hard
  rules, store memory, render response.
- The LLM chooses recommendation direction. Backend enforcement only validates
  actions, whole-share sizing, reserve cash, concentration limits, and impossible
  trades.
- If prediction or memory generation fails, return/log a clear failure. Do not
  create hidden deterministic investment recommendations as fallback.
- Company intelligence rows should be saved once and reused. Generate missing AI
  summaries on stored rows rather than re-summarizing the same item every run.

## Constraints

- Do not commit secrets, API keys, local credentials, or `.env` values.
- Preserve public response shapes unless the task explicitly changes them.
- Add migrations for model changes and verify them.
- Avoid moving slow external network work into hot request paths unless the user
  explicitly asks for fresh checks there.
- Keep prompts practical and compact. Do not put dynamic ticker data directly in
  markdown prompt files; pass it as structured context.
- Do not introduce broad dependencies or framework layers without a concrete
  reason in the current task.
- Do not revert user changes or use destructive git commands unless explicitly
  requested.

## Verification Checklist

Before finishing, choose the checks that match the change:

- Backend/service change: `manage.py check` plus targeted app tests.
- Model change: `makemigrations --check --dry-run`, inspect migration, then
  `migrate` when appropriate.
- AI prompt/schema change: targeted `ai_chat` tests and at least one import/check
  path that exercises the prompt loader.
- Data-fetching change: tests for duplicate handling, freshness checks, and
  missing external data behavior.
- Frontend/template change: run the page locally and check desktop/mobile layout
  if the change affects visible UI.

## Documentation Maintenance

Update docs in the same change when behavior, structure, runtime flow, or storage
shape changes:

- `docs/implementation_status.md`: high-level status and recently completed work.
- `docs/architecture_structure.md`: folder ownership, active runtime paths, and
  compatibility modules.
- `docs/company-intelligence.md`: company intelligence sources, refresh rules,
  storage fields, and summary behavior.
- `docs/ai_dataflow_visuals.md`: Mermaid diagrams for storage and AI flows.
- `ai_chat/README_AI.md`: AI modes, prediction context, memory layers, and LLM vs
  backend responsibilities.
- `docs/agents/*.md`: specialist briefs when ownership or verification rules
  change.

Keep docs practical and short. Prefer updating stale docs immediately over
leaving "almost correct" architecture notes behind.

## Specialist Briefs

Specialist role notes live in `docs/agents/`. Use them as task-specific context
only after this file. Keep those briefs short and update them when app ownership
or runtime paths change.
