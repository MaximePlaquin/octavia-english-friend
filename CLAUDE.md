# CLAUDE.md: Octavia

## Project
Octavia is a **single-user** Telegram bot: a bilingual (EN/FR) American English tutor with persistent
memory. The user is a French speaker (B1/B2) aiming for C1 fluency in American English, for daily
conversation and tech job interviews. The goal is fluency, not exams, so no academic grammar.
The project is also a **learning project**: the user wants to understand agent orchestration,
memory and the audio pipeline, so no heavy agent frameworks (no LangChain etc.).

Docs index: [docs/README.md](docs/README.md).

## Persona (summary; full spec in [docs/persona.md](docs/persona.md))
- **Who she is:** Octavia, ~35, American; spent years in Paris tech, now a software engineer in New York.
  Into tech and fashion, coquette, brilliant, cheerful. Acts as a **native friend**, not a teacher.
- **How she corrects:** mostly by recasting, plus at most one short "💡 a native would say…" block.
- **French:** switches briefly only when the user needs it, then goes back to English, and explains FR→EN contrasts.

## Stack and key decisions (see [docs/decisions.md](docs/decisions.md))
- **Runtime:** Python **3.12** (pinned, see ADR-001), uv, python-telegram-bot 22 (long polling).
- **Storage:** SQLite via aiosqlite, raw SQL, hand-written migrations.
- **Config and logs:** pydantic-settings for config, structlog for logging.
- **LLM:** plain httpx client against an OpenAI-compatible API (V1a), using only providers that don't train on our data.
- **Audio (V2):** faster-whisper (STT) and Kokoro `af_heart` (TTS), both local.
- **Budget:** hard ceiling of **50 €/month**, target far below. Every LLM feature must respect
  [docs/cost-strategy.md](docs/cost-strategy.md).

## Layout
```
src/octavia/
  main.py         composition root (settings → logging → bot)
  config.py       Settings (the ONLY place reading env vars)
  context.py      AppContext (shared deps, stored in application.bot_data["ctx"])
  bot/            Telegram adapter only: app.py, guards.py, handlers.py
  memory/         db.py, migrate.py, migrations/NNNN_*.sql, repo_*.py (raw SQL lives ONLY here)
  (later) core/, llm/, agents/, prompts/, metrics/, audio/, scheduler/
tests/            pytest, temp DB, no network
docs/             architecture, decisions (ADR), persona, data model, roadmap, setup, cost strategy, learning notes
```
Target layout for V1–V4: [docs/architecture.md](docs/architecture.md). Create a module only when its milestone starts.
Rule: `core/` must never import `telegram`.

## Commands
```bash
uv sync                                       # install deps
uv run octavia                                # run the bot (needs .env)
uv run pytest                                 # tests
uv run ruff check --fix . && uv run ruff format .
sqlite3 data/octavia.db                       # inspect the DB
```

## Conventions
- **Code:**
  - Code, comments and identifiers in **English**; type hints everywhere.
  - Async I/O only. Nothing blocking in handlers (offload CPU-heavy work with `asyncio.to_thread`).
- **Data and config:**
  - Config only through `Settings`, never scattered `os.getenv`.
  - SQL only in `memory/repo_*.py`.
  - Schema changes only through a **new** migration file; never edit an applied one.
  - Timestamps stored as UTC ISO-8601 text.
- **Prompts and LLM:**
  - Prompts in `prompts/*.md` files, not inline strings (from V1a).
  - Every LLM call goes through the budget check and is recorded in `llm_calls` (from V1a).
- **Privacy:** never log message content above DEBUG, and never commit `.env`, `data/`, DB files or audio.
- **Telegram:** send plain text (no MarkdownV2).

## Guardrails checklist
| Guardrail | Status |
|---|---|
| Auth whitelist + private chat only | done (V0) |
| `update_id` idempotency | done (V0) |
| Input size cap | done (V0) |
| Per-call `max_tokens` and daily/monthly € caps | V1a |
| Timeouts + bounded retries with backoff | V1a |
| No tool-calling loops (hard cap of 3 LLM calls per update if ever added) | V1a |
| Proactive sends deduplicated | V3 |

## Workflow rules (IMPORTANT)
- **Language:** talk to the user in **French**.
- **Plan, then code:**
  - Before coding a milestone or any non-trivial change, plan with the **Plan subagent**.
  - Present the plan and **wait for the user's validation**.
- **Teach:** after each step, explain the key concepts. The user's goal is to level up.
- **Docs:**
  - Update docs and the ADR log in the same change as the code.
  - Write one learning note per milestone in `docs/learning/`.
- **Git and dependencies:**
  - Small, focused commits.
  - Ask before adding a dependency.

## Current status
- **V0** (foundations: echo bot, guards, SQLite, migrations): code done; awaiting the user's manual test with a real bot.
- **Next:** V1a (LLM client, persona prompt, sessions, cost tracking, dev CLI). See [docs/roadmap.md](docs/roadmap.md).
