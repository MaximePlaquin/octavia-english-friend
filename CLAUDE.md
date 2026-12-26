# CLAUDE.md: Octavia

## Project
Octavia is a **single-user** Telegram bot: a bilingual (EN/FR) American English tutor with persistent
memory. The user is a French speaker (B1/B2) aiming for C1 fluency in American English, for daily
conversation and tech job interviews. The goal is fluency, not exams, so no academic grammar.
The project is also a **learning project**: the user wants to understand agent orchestration,
memory and the audio pipeline, so no heavy agent frameworks (no LangChain etc.).

Docs index: [docs/README.md](docs/README.md). Starting without context? Read [docs/maintenance.md](docs/maintenance.md) and [docs/journal.md](docs/journal.md) first.
User guide (non-technical, FR): [docs/guide-utilisateur.md](docs/guide-utilisateur.md). Diagram: [docs/architecture.excalidraw](docs/architecture.excalidraw).

## Persona (summary; full spec in [docs/persona.md](docs/persona.md))
- **Who she is:** Octavia, ~35, American; spent years in Paris tech, now a software engineer in New York.
  Into tech and fashion, coquette, brilliant, cheerful. Acts as a **native friend**, not a teacher.
- **How she corrects:** silent recast (never points out a mistake in the body), plus a rare one-line "💡 A native would say: "…" <why ≤10 words>". 2–4 sentences, under 60 words, one question (ADR-014).
- **French:** switches briefly only when the user needs it, then goes back to English, and explains FR→EN contrasts.

## Stack and key decisions (see [docs/decisions.md](docs/decisions.md))
- **Runtime:** Python **3.12** (pinned, see ADR-001), uv, python-telegram-bot 22 (long polling).
- **Storage:** SQLite via aiosqlite, raw SQL, hand-written migrations.
- **Config and logs:** pydantic-settings for config, structlog for logging.
- **LLM:**
  - Multi-provider behind our own `LLMProvider` port (ADR-009): an Anthropic SDK adapter (prompt caching) and a hand-written OpenAI-compatible httpx adapter.
  - Models, prices and roles live in `config/models.toml`.
  - Only providers that don't train on our data.
- **Audio (V2):** faster-whisper small int8 (STT) and Kokoro `af_heart` (TTS), both local; PyAV for OGG/Opus (no system ffmpeg).
- **Budget:** hard ceiling of **50 €/month**, target far below. Every LLM feature must respect
  [docs/cost-strategy.md](docs/cost-strategy.md).

## Layout
```
src/octavia/
  main.py         composition root (settings → logging → bot)
  config.py       Settings (the ONLY place reading env vars)
  context.py      AppContext (shared deps, stored in application.bot_data["ctx"])
  bootstrap.py    builds AppContext (shared by bot, devcli, bakeoff)
  bot/            Telegram adapter only: app.py, guards.py, handlers.py, send.py
  core/           orchestrator, llm_gateway (ONLY path to an LLM), budget, sessions, history, tokens, clock,
                  analysis (analyze_session state machine), analysis_worker (asyncio background task), memory_view
  llm/            types, errors, registry (models.toml), pricing, retry, providers/{anthropic,openai_compat,fake}
  agents/         tutor.py (tutor ChatRequest), analyst.py (analyst request + JSON validation)
  prompts/        tutor_system.md, analyst_system.md (+ frozen tutor_system_vN.md for evals only; loader with content-hash version)
  evals/          bakeoff.py (blind model comparison); scenarios in /evals/tutor_scenarios.toml
  memory/         db.py, migrate.py, migrations/NNNN_*.sql, repo_*.py (raw SQL lives ONLY here)
  metrics/        local metrics: MATTR, French share, decayed weakness scores
  core/voice.py   handle_user_voice: STT → handle_user_text → TTS (ADR-019)
  core/proactive.py, proactive_worker.py   V3: when/what to text first (pure) + worker, Sender port, /nudge (ADR-021)
  core/drill.py   /pronounce read-aloud drills: state in SQLite, routing of voice notes (ADR-020)
  pronunciation/  pure logic: phones (IPA classes), align, assess (known confusions), feedback, bank/select, data/*.toml
  devcli.py       terminal chat (/debug /cost /new /stats /pronounce /attempt /nudge /analyze /memory /forget)
  audio/          types (ports), stt (faster-whisper), tts (Kokoro), codec (PyAV), phonemes (wav2vec2 ONNX) + ctc + g2p (espeak), text, models, cli, fake
tests/            pytest, temp DB, no network
docs/             architecture, decisions (ADR), persona, data model, roadmap, setup, cost strategy, learning notes
```
Target layout for V1–V4: [docs/architecture.md](docs/architecture.md). Create a module only when its milestone starts.
Rule: `core/` must never import `telegram`.

## Commands
```bash
uv sync                                       # install deps
uv run octavia                                # run the bot (needs .env)
uv run octavia-chat                           # terminal chat (/debug /cost /new /stats /pronounce /attempt /nudge /analyze /memory /forget)
uv run octavia-voice setup|check              # download / test the local voice models
uv run octavia-bakeoff ping|run|score|reveal  # blind model comparison
uv run octavia-bakeoff run --prompts v2,current  # blind prompt A/B on the tutor model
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
  - Prompts live in `prompts/*.md` files, not inline strings.
  - Every LLM call goes through `core/llm_gateway.py`, which checks the budget and records the call in `llm_calls`.
  - The stable prompt goes first and the volatile part last; no timestamps in system prompts (prompt caching).
  - Money is stored as integer micro-units.
  - One retry layer per provider.
- **Privacy:** never log message content above DEBUG, and never commit `.env`, `data/`, DB files or audio.
- **Telegram:** send plain text (no MarkdownV2).

## Guardrails checklist
| Guardrail | Status |
|---|---|
| Auth whitelist + private chat only | done (V0) |
| `update_id` idempotency | done (V0) |
| Input size cap | done (V0) |
| Per-call `max_tokens` and daily/monthly € caps (worst case checked before the call), degraded mode | done (V1a) |
| Timeouts + one bounded retry layer + 60 s hard deadline | done (V1a) |
| Failed calls recorded with a pessimistic cost | done (V1a) |
| No tool-calling loops (hard cap of 3 LLM calls per update if ever added) | done (V1a, no tools) |
| Analyst: ≤2 LLM calls per attempt, ≤3 attempts per session, attempt recorded before the call | done (V1b) |
| Analyst deferred in the degraded budget zone; tiny sessions skipped | done (V1b) |
| Analyst excerpts verified against the transcript (anti-hallucination) | done (V1b) |
| Background writes on `ctx.bg_db` in one transaction; never a transaction across an LLM call | done (V1b) |
| Proactive sends deduplicated (claimed before send, ≤ 1 per local day) | done (V3) |

## Workflow rules (IMPORTANT)
- **Language:** talk to the user in **French**.
- **Plan, then code:**
  - Before coding a milestone or any non-trivial change, plan with the **Plan subagent**.
  - Then **proceed on your own judgment** (user's request, 2026-12-08): the user gave all the requirements. Only ask when a decision is truly theirs (spending beyond the plan, a new dependency, something irreversible), and keep questions short.
- **Teach:** after each step, explain the key concepts. The user's goal is to level up.
- **Docs:**
  - Update docs and the ADR log in the same change as the code.
  - Write one learning note per milestone in `docs/learning/`.
  - Add an entry at the top of `docs/journal.md` for each milestone or notable change; keep `docs/guide-utilisateur.md` (user-facing features/commands) and `docs/architecture.excalidraw` (if a layer changes) in sync.
- **Git and dependencies:**
  - Small, focused commits.
  - Ask before adding a dependency.
  - The GitHub repo is **public** (MIT, ADR-022): push only when the user asks, and check that no secret or personal data is included. Commit with the GitHub `noreply` email (docs/maintenance.md §8).

## Current status
- **V0** (foundations: echo bot, guards, SQLite, migrations): ✅ done, manually validated with a real bot (2026-12-08).
- **V1a** (Octavia talks): ✅
  - Blind bake-off done (2026-12-08, ADR-013): **tutor = Haiku 5.5**, analyst = Sonnet 5.5 (V1b).
  - Tutor prompt v3 (ADR-014), chosen by a blind prompt A/B with automatic checks. Extended since (ADR-018 memory + voice, ADR-021 opener); older versions are frozen up to v4.
- **V1b** (end-of-session analyst + memory): ✅ code done, 120 tests green, real run OK (0.017 €/session). ADR-015/016/017.
  - **Pending:** the user's manual tests (docs/setup.md §7 leftovers and §8).
- **V1c** (closed loop): ✅ memory block frozen per session in the tutor prompt (ADR-018), `/stats`.
- **V2** (voice): ✅ local Whisper small + Kokoro af_heart via PyAV (ADR-019); ~6 s end to end, 0 € audio. 138 tests.
  - Validated by the user on Telegram (2026-12-08): ~6 s per voice turn, prompt cache hit, ~0.0001 €/reply.
- **V2b** (pronunciation): ✅ `/pronounce` read-aloud drills, local phoneme recognition, deterministic feedback, 0 € (ADR-020). 167 tests; self-test in `octavia-voice check`.
  - **Pending:** calibration on the user's real recordings (docs/setup.md §11).
- **V3** (proactive): ✅ Octavia texts first once a day (follow-ups, challenges, /pronounce invites), Sunday review, `/nudge`, at-most-once (ADR-021). 193 tests.
  - **Pending:** the user's real check (docs/setup.md §12).
- **Open source** (2026-12-26): public repo, MIT license (ADR-022).
- **Next:** no rush, the user said hosting can wait (2026-12-26). V4 (`/interview` mode, Docker, VPS, encrypted backups). See [docs/roadmap.md](docs/roadmap.md).
