"""Session lifecycle: one session = one stretch of conversation.

A session idle for more than SESSION_IDLE_MINUTES is closed lazily (when the next message
arrives) and a new one is opened. In V1b, closed sessions are what the analyst processes.
"""

from datetime import datetime, timedelta

import aiosqlite
import structlog

from octavia.memory import repo_sessions
from octavia.memory.repo_sessions import Channel

log = structlog.get_logger()


async def get_or_open_session(
    db: aiosqlite.Connection, channel: Channel, now: datetime, idle_minutes: int
) -> int:
    current = await repo_sessions.find_open(db, channel)
    if current is not None:
        last = datetime.fromisoformat(current["last_activity_at"])
        if now - last <= timedelta(minutes=idle_minutes):
            return int(current["id"])
        await repo_sessions.close_session(db, current["id"], current["last_activity_at"])
        log.info("session.closed", session_id=current["id"], reason="idle")
    session_id = await repo_sessions.open_session(db, channel, now)
    log.info("session.opened", session_id=session_id, channel=channel)
    return session_id


async def close_open_session(db: aiosqlite.Connection, channel: Channel, now: datetime) -> None:
    current = await repo_sessions.find_open(db, channel)
    if current is not None:
        await repo_sessions.close_session(db, current["id"], now.isoformat(timespec="seconds"))
