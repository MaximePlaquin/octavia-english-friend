-- 0002: V1a. Conversation sessions + one row per LLM call (tokens, cost, latency).

-- A session = a stretch of conversation. A new one starts after SESSION_IDLE_MINUTES of silence.
-- channel keeps terminal (devcli) and Telegram conversations apart; they share the budget.
CREATE TABLE sessions (
    id               INTEGER PRIMARY KEY,
    channel          TEXT NOT NULL CHECK (channel IN ('telegram', 'cli')),
    mode             TEXT NOT NULL DEFAULT 'chat' CHECK (mode IN ('chat', 'interview')),
    status           TEXT NOT NULL DEFAULT 'open'
                     CHECK (status IN ('open', 'closed', 'analyzed', 'analysis_failed')),
    started_at       TEXT NOT NULL,
    last_activity_at TEXT NOT NULL,
    ended_at         TEXT
);
CREATE INDEX idx_sessions_open ON sessions (channel, status, last_activity_at);

-- V0 rows keep session_id = NULL.
ALTER TABLE messages ADD COLUMN session_id INTEGER REFERENCES sessions (id);
CREATE INDEX idx_messages_session ON messages (session_id, id);

-- Every LLM call, successful or not. This is the source of truth for the budget.
-- Money is stored in integer micro-units (1 µ€ = 0.000001 €) to avoid float drift.
CREATE TABLE llm_calls (
    id                 INTEGER PRIMARY KEY,
    created_at         TEXT    NOT NULL,
    purpose            TEXT    NOT NULL CHECK (purpose IN ('tutor', 'analyst', 'bakeoff', 'smoke')),
    role               TEXT    CHECK (role IN ('tutor', 'degraded', 'analyst')),
    session_id         INTEGER REFERENCES sessions (id),
    provider           TEXT    NOT NULL,
    model              TEXT    NOT NULL,
    prompt_version     TEXT,
    status             TEXT    NOT NULL CHECK (status IN ('ok', 'truncated', 'refused', 'error')),
    stop_reason        TEXT,
    error_type         TEXT,
    input_tokens       INTEGER NOT NULL DEFAULT 0,   -- uncached input only
    cache_read_tokens  INTEGER NOT NULL DEFAULT 0,
    cache_write_tokens INTEGER NOT NULL DEFAULT 0,
    output_tokens      INTEGER NOT NULL DEFAULT 0,
    cost_usd_micros    INTEGER NOT NULL DEFAULT 0,
    usd_to_eur         REAL    NOT NULL,
    cost_eur_micros    INTEGER NOT NULL DEFAULT 0,
    cost_is_estimate   INTEGER NOT NULL DEFAULT 0 CHECK (cost_is_estimate IN (0, 1)),
    latency_ms         INTEGER,
    request_id         TEXT
);
CREATE INDEX idx_llm_calls_created_at ON llm_calls (created_at);
