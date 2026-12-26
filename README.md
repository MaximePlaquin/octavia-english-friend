# Octavia 🗽

**An AI English tutor that lives in Telegram.** She chats like a native friend, by text or voice, remembers your mistakes and your life from one conversation to the next, coaches your pronunciation, and texts you first when you forget to practice.

I'm a French speaker working towards fluent American English. I built Octavia for my own daily practice, and to learn how LLM applications work under the hood: orchestration, memory, evaluation, cost control and audio. That's why there is no LangChain or agent framework here.

`Python 3.12` · `asyncio` · `SQLite` · `Claude (Haiku + Sonnet)` · `Whisper` · `Kokoro TTS` · `wav2vec2 / ONNX` · `193 tests`

**Contents:** [What it does](#what-it-does) · [Architecture](#architecture) · [Engineering highlights](#engineering-highlights) · [Results](#results) · [Limits and next steps](#limits-and-next-steps) · [Run it](#run-it) · [How it was built](#how-it-was-built) · [Documentation](#documentation) · [Contributing](#contributing) · [License](#license)

## What it does

| Feature | How it behaves |
|---|---|
| **Conversation** | Short replies, one question at a time. Mistakes are fixed silently by reusing the right form; a one-line tip appears only when it matters. |
| **French fallback** | Say you're lost and she explains briefly in French, then returns to English. |
| **Voice** | Send a voice note, get a voice note back, plus the transcript. |
| **Long-term memory** | After each conversation, an analyst model extracts recurring mistakes, expressions taught and personal facts. The next conversation uses them. |
| **Pronunciation drills** | Read a sentence aloud; the bot compares the sounds you made with the expected ones and targets typical French-speaker confusions (*th*, *ship/sheep*, *h*, *-ed*…). |
| **Daily check-in** | One message a day at most, only if you haven't practiced, plus a weekly review on Sunday. |
| **Progress** | `/stats` shows weak spots, expressions, sounds and spending. |

A reply from an evaluation run:

> **User:** I am agree with you, it depends of the context and of the team.
>
> **Octavia:** Totally agree! Some teams click so much better when they're in the same room. My team's sprint planning is way smoother in person. Have you noticed that in your own job?
>
> 💡 A native would say: "I agree with you. It depends on the context and the team." "Agree" needs no "am," and "depends" takes "on."

## Architecture

One process, one asyncio event loop, one SQLite file. Telegram is only an adapter: the core never imports it, so the same logic also runs in a terminal chat.

```mermaid
flowchart TB
    TG["Telegram"] <--> BOT["bot/<br/>guards, handlers"]
    BOT <--> CORE["core/<br/>orchestrator, voice, drills"]
    CLI["Terminal chat"] <--> CORE
    CORE <--> AUDIO["audio/ + pronunciation/<br/>Whisper, Kokoro, wav2vec2 (local)"]
    CORE <--> DB[("SQLite")]
    CORE <--> GW["llm_gateway<br/>budget, timeouts, cost log"]
    DB <--> WORK["Background workers<br/>analyst, daily check-in"]
    GW <--> WORK
    GW <--> LLM["LLM providers<br/>Claude Haiku / Sonnet"]
```

**The learning loop** is the heart of the project:

```mermaid
flowchart LR
    A["You chat"] --> B["Session ends<br/>20 min idle or /new"]
    B --> C["Sonnet extracts<br/>mistakes, expressions, facts"]
    C --> D["Code checks quotes<br/>against the transcript"]
    D --> E[("Memory")]
    E --> F["Short summary added<br/>to the next session's prompt"]
    F --> A
```

**A voice note:** Whisper transcribes it locally, the text takes the same path as a typed message, Haiku writes the reply, and Kokoro speaks it locally.

## Engineering highlights

**Hard limits on LLM spending.** Every call goes through a single gateway that checks the *worst-case* cost against daily and monthly caps before sending anything, then logs tokens, latency and cost. Failed calls are counted too, because they may still be billed. Money is stored as integers, never floats. → [`core/llm_gateway.py`](src/octavia/core/llm_gateway.py)

**Memory that resists hallucination.** For every mistake or expression, the analyst must quote the conversation word for word. The code searches for that quote in the real transcript and drops the item if it isn't there. Invalid output gets one repair attempt, never a loop. → [`agents/analyst.py`](src/octavia/agents/analyst.py)

**Memory without a vector database.** Everything worth remembering fits in about 200 tokens, so there is nothing to retrieve. Weak spots are ranked with a 14-day half-life, so mistakes you stopped making fade away. The summary is frozen for the session to keep the prompt cache valid. → [ADR-017, ADR-018](docs/decisions.md)

**Pronunciation feedback without an LLM.** Speech-to-text hides accents because it guesses the intended word. Drills use a phoneme recognizer instead, align its output with the expected sounds (Needleman-Wunsch), and flag only known confusions. The feedback is rule-based and free. → [`pronunciation/`](src/octavia/pronunciation)

**Never two daily messages.** The day is reserved in the database *before* the message is written and sent. After a crash, a message may be lost but never duplicated. Code picks the topic; the LLM only words it, with a template as fallback. → [`core/proactive_worker.py`](src/octavia/core/proactive_worker.py)

**Private by design.** The bot answers a single Telegram account, audio is processed on the machine and never written to disk by the bot, and message content is only logged at debug level. Text does go to the LLM provider, and Telegram carries the messages.

All 22 design decisions, with alternatives and limits, are in the [decision log](docs/decisions.md) (in French).

## Results

**Choosing the model with a blind test.** Three models answered the same 6 scenarios with the same prompt. I scored the anonymized replies before seeing which model wrote them. The cheapest won:

| Model | My score /5 | Median latency | Estimated € / month* |
|---|---|---|---|
| **Claude Haiku 5.5** (chosen) | **4.10** | **1.4 s** | **0.11** |
| Claude Sonnet 5.5 | 3.53 | 2.1 s | 1.97 |
| GPT-6.2 Sol | 2.57 | 3.6 s | 2.35 |

*\*30 replies a day, without prompt caching. One rater and 6 single-turn scenarios: enough to choose for my own use, not a general benchmark. [Full report](docs/evals/2026-12-08-tutor-bakeoff.md).*

Sonnet runs the analyst, where rigor matters more than speed.

**Improving the prompt with measurements.** Automatic checks compared prompt versions on 9 scenarios, run twice per comparison:

| | First prompt | Third version |
|---|---|---|
| Replies containing a tip | 78–89 % | 44 % |
| Replies asking more than one question | 33–44 % | 0–22 % |
| Length of the tip's explanation | 22–33 words | 7–9 words |

**In real use so far** (small sample):
- **Text reply:** about €0.0001 and 1.2 s of model time.
- **End-of-session analysis:** about €0.02.
- **Voice reply:** about 6 s end to end on a Mac, with no audio cost.

## Limits and next steps

- **It runs on my Mac**, not on a server: no computer, no Octavia. Docker, a VPS and encrypted backups are next.
- **Pronunciation thresholds are not calibrated on real recordings yet.** They were tuned on synthetic speech, including a simulated French accent. Stress and intonation are not assessed.
- **The analyst has no accuracy benchmark yet.** Quote checking filters out invented quotes, but not wrong explanations or missed errors, and personal facts are not quote-checked.
- **Single user by choice.** Supporting several users would mean rethinking the database and the authentication.
- A structured **job interview mode** is planned.

## Run it

You need [uv](https://docs.astral.sh/uv/), a Telegram bot token and an Anthropic API key.

```bash
git clone https://github.com/MaximePlaquin/octavia-english-friend.git
cd octavia-english-friend
uv sync
cp .env.example .env            # fill in TELEGRAM_BOT_TOKEN, ALLOWED_USER_ID, ANTHROPIC_API_KEY
uv run octavia-voice setup      # optional: local voice models, about 1 GB
uv run octavia                  # start the bot
```

Other commands:

```bash
uv run octavia-chat             # talk to Octavia in the terminal, without Telegram
uv run pytest                   # 193 tests, no network needed
uv run octavia-bakeoff run      # blind model comparison (calls paid APIs)
```

## How it was built

I built this project with Claude Code as a coding assistant, and the commit history shows it. I set the requirements and the constraints (budget, privacy, no framework), scored the models blind and tested the bot on Telegram. Each milestone comes with a decision log and a learning note, because understanding the system was half of the goal.

## Documentation

The detailed documentation is in French.

| Document | Content |
|---|---|
| [User guide](docs/guide-utilisateur.md) | Install and use the bot, no technical knowledge needed |
| [Architecture](docs/architecture.md) | Layers, message flow, guardrails |
| [Decision log](docs/decisions.md) | The 22 decisions, with alternatives and consequences |
| [Data model](docs/data-model.md) | SQLite schema and migrations |
| [Cost strategy](docs/cost-strategy.md) | How spending stays low |
| [Learning notes](docs/learning/) | Key concepts, one note per milestone |
| [Maintenance guide](docs/maintenance.md) and [journal](docs/journal.md) | Pick up the project without context |
| [Excalidraw diagram](docs/architecture.excalidraw) | Simplified overview, opens on [excalidraw.com](https://excalidraw.com) |

## Contributing

You are free to clone the project, run your own Octavia and adapt it. To suggest a change, fork the repository, create a branch, and open a pull request. Before you do, run:

```bash
uv run pytest
uv run ruff check . && uv run ruff format --check .
```

Never commit your `.env` file or anything from `data/`: they hold your keys and your conversations. For a bug or an idea, open an issue.

## License

The code in this repository is under the [MIT license](LICENSE): use it, change it and share it, as long as you keep the copyright notice.

Dependencies and voice models keep their own licenses. In particular, the pronunciation and voice features rely on `phonemizer` and eSpeak NG, which are under GPL-3.0. That matters if you redistribute the application bundled with them, not if you just run it.
