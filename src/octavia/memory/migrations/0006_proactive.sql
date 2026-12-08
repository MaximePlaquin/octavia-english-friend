-- 0006: V3. Proactive messages (ADR-021), runtime preferences, llm_calls purpose 'proactive'.

-- One row per proactive message, CLAIMED BEFORE composing/sending (at-most-once, ADR-006):
-- a crash mid-send leaves 'pending' → 'abandoned', never a second message.
CREATE TABLE proactive_sends (
    id                  INTEGER PRIMARY KEY,
    dedupe_key          TEXT NOT NULL UNIQUE,      -- 'daily:2026-12-09' | 'weekly:2026-12-13'
    job                 TEXT NOT NULL CHECK (job IN ('daily', 'weekly')),
    local_date          TEXT NOT NULL UNIQUE,      -- at most one proactive message per local day
    content_kind        TEXT CHECK (content_kind IN
                        ('followup', 'challenge', 'expression', 'pronounce', 'opener', 'weekly')),
    target              TEXT,   -- 'fact:12:2026-12-08' | error category | sound | expression
    text_source         TEXT CHECK (text_source IN ('llm', 'template')),
    status              TEXT NOT NULL DEFAULT 'pending'
                        CHECK (status IN ('pending', 'sent', 'failed', 'abandoned')),
    error_type          TEXT,   -- blocked | network | user_active | internal
    text                TEXT,
    message_id          INTEGER REFERENCES messages (id),
    telegram_message_id INTEGER,
    attached_session_id INTEGER REFERENCES sessions (id),  -- the session the reply opened
    created_at          TEXT NOT NULL,
    sent_at             TEXT
);
CREATE INDEX idx_proactive_status ON proactive_sends (status, sent_at);

-- Preferences changed from the chat (/nudge). Settings are defaults; rows here override.
CREATE TABLE app_prefs (
    key        TEXT PRIMARY KEY,
    value      TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- llm_calls: allow purpose 'proactive'. SQLite cannot ALTER a CHECK → rebuild the table.
CREATE TABLE llm_calls_new (
    id                 INTEGER PRIMARY KEY,
    created_at         TEXT    NOT NULL,
    purpose            TEXT    NOT NULL
                       CHECK (purpose IN ('tutor', 'analyst', 'bakeoff', 'smoke', 'proactive')),
    role               TEXT    CHECK (role IN ('tutor', 'degraded', 'analyst')),
    session_id         INTEGER REFERENCES sessions (id),
    provider           TEXT    NOT NULL,
    model              TEXT    NOT NULL,
    prompt_version     TEXT,
    status             TEXT    NOT NULL CHECK (status IN ('ok', 'truncated', 'refused', 'error')),
    stop_reason        TEXT,
    error_type         TEXT,
    input_tokens       INTEGER NOT NULL DEFAULT 0,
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
INSERT INTO llm_calls_new SELECT * FROM llm_calls;
DROP TABLE llm_calls;
ALTER TABLE llm_calls_new RENAME TO llm_calls;
CREATE INDEX idx_llm_calls_created_at ON llm_calls (created_at);
