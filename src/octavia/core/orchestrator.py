"""The orchestrator: text in → text out. Knows nothing about Telegram (any channel can use it).

Per message:
  session → load history → store user message → build tutor request → gateway (budget, call,
  accounting) → handle stop reason → store reply → touch session.
"""

import re
from dataclasses import dataclass

import structlog

from octavia.agents.tutor import build_tutor_request, tutor_prompt
from octavia.context import AppContext
from octavia.core.sessions import get_or_open_session
from octavia.llm import pricing
from octavia.llm.errors import BudgetExceeded, LLMError
from octavia.memory import repo_messages, repo_sessions
from octavia.memory.repo_messages import InputType
from octavia.memory.repo_sessions import Channel

log = structlog.get_logger()

BUDGET_REPLY = (
    "I'm all talked out for today 😅 Let's pick this up tomorrow, okay? "
    "(Budget du jour atteint, on reprend demain !)"
)
ERROR_REPLY = "Ugh, my phone is acting up 😬 Can you send that again in a minute?"
REFUSAL_REPLY = "Hmm, let's talk about something else! What's new with you today?"


@dataclass(frozen=True)
class Reply:
    text: str
    status: str  # ok | truncated | refused | budget | error
    model: str | None = None
    cost_eur: float = 0.0
    session_id: int | None = None


def cut_at_last_sentence(text: str) -> str:
    """For replies cut by max_tokens: keep up to the last complete sentence."""
    matches = list(re.finditer(r"[.!?…](?:\s|$)", text))
    return text[: matches[-1].end()].rstrip() if matches else text.rstrip() + "…"


async def handle_user_text(
    ctx: AppContext,
    text: str,
    channel: Channel,
    *,
    input_type: InputType = "text",
    telegram_message_id: int | None = None,
) -> Reply:
    settings, db, now = ctx.settings, ctx.db, ctx.clock.now()
    session_id = await get_or_open_session(db, channel, now, settings.session_idle_minutes)

    history = await repo_messages.session_history(db, session_id)
    await repo_messages.add_message(
        db, "user", text, input_type, telegram_message_id, session_id=session_id
    )
    await repo_sessions.touch(db, session_id, now)

    prompt = tutor_prompt()
    request = build_tutor_request(
        history,
        text,
        max_tokens=settings.tutor_max_tokens,
        history_budget_tokens=settings.history_token_budget,
        prompt=prompt,
    )

    try:
        result = await ctx.gateway.complete(
            request,
            purpose="tutor",
            role="tutor",
            session_id=session_id,
            prompt_version=prompt.version,
        )
    except BudgetExceeded:
        return Reply(BUDGET_REPLY, "budget", session_id=session_id)
    except LLMError as exc:
        log.error("orchestrator.llm_error", error=type(exc).__name__)
        return Reply(ERROR_REPLY, "error", session_id=session_id)

    resp = result.response
    if resp.stop_reason == "refusal" or not resp.text.strip():
        return Reply(REFUSAL_REPLY, "refused", result.spec.alias, session_id=session_id)

    reply_text = resp.text.strip()
    status = "ok"
    if resp.stop_reason == "max_tokens":
        reply_text, status = cut_at_last_sentence(reply_text), "truncated"

    # Only real model replies go into the history (not canned lines).
    await repo_messages.add_message(db, "assistant", reply_text, session_id=session_id)
    return Reply(
        reply_text,
        status,
        result.spec.alias,
        pricing.micros_to_eur(result.cost_eur_micros),
        session_id,
    )
