"""AppContext: the shared dependencies, built once in `main.py` and passed around.

This is "dependency injection by hand": handlers receive what they need from here
instead of importing globals, which keeps them testable.
"""

from dataclasses import dataclass, field
from datetime import UTC, datetime

import aiosqlite

from octavia.config import Settings


@dataclass
class AppContext:
    settings: Settings
    db: aiosqlite.Connection
    started_at: datetime = field(default_factory=lambda: datetime.now(UTC))
