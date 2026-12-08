"""AppContext: the shared dependencies, built once (see bootstrap.py) and passed around.

This is "dependency injection by hand": code receives what it needs from here
instead of importing globals, which keeps it testable (tests build one with fakes).
"""

from dataclasses import dataclass, field
from datetime import UTC, datetime

import aiosqlite

from octavia.audio.types import PronunciationEngines, VoiceEngines
from octavia.config import Settings
from octavia.core.clock import Clock
from octavia.core.llm_gateway import LLMGateway


@dataclass
class AppContext:
    settings: Settings
    db: aiosqlite.Connection
    gateway: LLMGateway
    clock: Clock
    # Second connection for background work (the analyst). One SQLite connection = one
    # transaction: sharing it with the handlers could commit or roll back their writes
    # mid-way. Multi-statement writes go through memory.db.transaction() on this one.
    bg_db: aiosqlite.Connection | None = None
    # Local speech engines (V2). None when voice is disabled or the models are missing.
    voice: VoiceEngines | None = None
    # Pronunciation drills (V2b). None when disabled or the phoneme model is missing.
    pronunciation: PronunciationEngines | None = None
    started_at: datetime = field(default_factory=lambda: datetime.now(UTC))
