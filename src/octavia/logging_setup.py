"""Structured logging with structlog.

- `console` format: coloured, human-readable lines for local dev.
- `json` format: one JSON object per line, for the VPS (easy to grep / ship).

Privacy rule: message *content* is only ever logged at DEBUG level.
"""

import logging
import sys

import structlog


def setup_logging(level: str = "INFO", fmt: str = "console") -> None:
    log_level = getattr(logging, level)

    # Route stdlib logging (python-telegram-bot, httpx…) through the same output.
    logging.basicConfig(format="%(message)s", stream=sys.stdout, level=log_level)
    # httpx logs every request URL at INFO, and Telegram URLs contain the bot token.
    logging.getLogger("httpx").setLevel(logging.WARNING)

    renderer: structlog.typing.Processor = (
        structlog.processors.JSONRenderer() if fmt == "json" else structlog.dev.ConsoleRenderer()
    )

    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,  # per-update context (update_id…)
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            renderer,
        ],
        wrapper_class=structlog.make_filtering_bound_logger(log_level),
        cache_logger_on_first_use=True,
    )
