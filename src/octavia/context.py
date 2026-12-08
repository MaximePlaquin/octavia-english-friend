"""AppContext: the shared dependencies, built once (see bootstrap.py) and passed around.

This is "dependency injection by hand": code receives what it needs from here
instead of importing globals, which keeps it testable (tests build one with fakes).
"""

from dataclasses import dataclass, field
from datetime import UTC, datetime

import aiosqlite

from octavia.config import Settings
from octavia.core.clock import Clock
from octavia.core.llm_gateway import LLMGateway


@dataclass
class AppContext:
    settings: Settings
    db: aiosqlite.Connection
    gateway: LLMGateway
    clock: Clock
    started_at: datetime = field(default_factory=lambda: datetime.now(UTC))
