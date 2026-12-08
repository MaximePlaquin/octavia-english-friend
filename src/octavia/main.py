"""Composition root: the only place where all the pieces are wired together.

settings → logging → bot application (DB opened + migrated at startup, closed at shutdown)
"""

import sys

import structlog
from pydantic import ValidationError

from octavia import __version__
from octavia.bot.app import build_application
from octavia.config import Settings
from octavia.logging_setup import setup_logging


def run() -> None:
    try:
        settings = Settings()  # type: ignore[call-arg]  # values come from env/.env
    except ValidationError as exc:
        # Fail fast with a readable error instead of a crash deep inside the bot.
        print("❌ Invalid configuration (check your .env, see .env.example):", file=sys.stderr)
        for err in exc.errors():
            field = ".".join(str(p) for p in err["loc"]).upper()
            print(f"  - {field}: {err['msg']}", file=sys.stderr)
        sys.exit(1)

    setup_logging(settings.log_level, settings.log_format)
    log = structlog.get_logger()
    log.info("octavia.starting", version=__version__, db=str(settings.database_path))

    application = build_application(settings)
    # Long polling: we ask Telegram for new updates; no public URL needed.
    # drop_pending_updates=False → messages sent while the bot was offline are still handled.
    application.run_polling(drop_pending_updates=False, allowed_updates=["message"])
    log.info("octavia.stopped")
