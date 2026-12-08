-- 0001: V0 foundations.
-- Conventions: timestamps = UTC ISO-8601 TEXT; booleans = INTEGER 0/1; enums = CHECK constraints.

-- Idempotency guard: every Telegram update we have started to handle.
-- "At most once" delivery: the id is recorded BEFORE processing.
CREATE TABLE processed_updates (
    update_id   INTEGER PRIMARY KEY,
    received_at TEXT    NOT NULL
);

-- Every message exchanged with Octavia (user and assistant).
-- session_id is added in a later migration (V1a).
CREATE TABLE messages (
    id                  INTEGER PRIMARY KEY,
    role                TEXT    NOT NULL CHECK (role IN ('user', 'assistant')),
    content             TEXT    NOT NULL,
    input_type          TEXT    NOT NULL DEFAULT 'text' CHECK (input_type IN ('text', 'voice')),
    telegram_message_id INTEGER,
    word_count          INTEGER NOT NULL DEFAULT 0,
    created_at          TEXT    NOT NULL
);

CREATE INDEX idx_messages_created_at ON messages (created_at);
