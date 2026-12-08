-- 0003: V1b. End-of-session analyst runs + the learner's persistent memory.
-- Re-analysing a session is idempotent: everything tied to a session is deleted then re-inserted
-- in ONE transaction (repo_memory.replace_session_memory). Weakness scores are NOT stored:
-- they are computed at read time from error_occurrences with exponential decay (ADR-017).

-- One row per analysis attempt. The row is written BEFORE the LLM call, so a crash still
-- counts as an attempt (a "poisoned" session can never loop forever).
CREATE TABLE analyst_runs (
    id              INTEGER PRIMARY KEY,
    session_id      INTEGER NOT NULL REFERENCES sessions (id),
    attempt         INTEGER NOT NULL CHECK (attempt >= 1),
    status          TEXT    NOT NULL
                    CHECK (status IN ('running', 'ok', 'skipped', 'deferred', 'failed')),
    -- skipped: too_short | too_old | forgotten ; deferred: budget ;
    -- failed: invalid_output | refused | llm_error | abandoned | internal
    reason          TEXT,
    error_type      TEXT,
    forced          INTEGER NOT NULL DEFAULT 0 CHECK (forced IN (0, 1)),
    model           TEXT,
    prompt_version  TEXT,
    call_count      INTEGER NOT NULL DEFAULT 0 CHECK (call_count BETWEEN 0 AND 2),
    cost_eur_micros INTEGER NOT NULL DEFAULT 0 CHECK (cost_eur_micros >= 0),
    transcript_messages  INTEGER,
    transcript_truncated INTEGER NOT NULL DEFAULT 0 CHECK (transcript_truncated IN (0, 1)),
    items_kept      INTEGER,
    items_dropped   INTEGER,
    raw_output      TEXT,              -- capped at 20k chars (post-mortem of failures)
    started_at      TEXT    NOT NULL,
    finished_at     TEXT,
    UNIQUE (session_id, attempt)
);
-- At most one in-flight analysis per session, even across processes (bot + devcli): a lock.
CREATE UNIQUE INDEX ux_analyst_runs_running ON analyst_runs (session_id) WHERE status = 'running';
CREATE INDEX idx_analyst_runs_session ON analyst_runs (session_id, status, finished_at);

CREATE TABLE error_occurrences (
    id             INTEGER PRIMARY KEY,
    session_id     INTEGER NOT NULL REFERENCES sessions (id),
    run_id         INTEGER NOT NULL REFERENCES analyst_runs (id),
    message_id     INTEGER REFERENCES messages (id),      -- learner message holding the excerpt
    category       TEXT    NOT NULL CHECK (category IN ('calque', 'false_friend',
                       'basic_vocabulary', 'collocation', 'phrasal_idiom', 'tense',
                       'preposition', 'article', 'naturalness')),
    original       TEXT    NOT NULL CHECK (length(original) BETWEEN 1 AND 300),
    corrected      TEXT    NOT NULL CHECK (length(corrected) BETWEEN 1 AND 300),
    explanation_fr TEXT    NOT NULL CHECK (length(explanation_fr) BETWEEN 1 AND 400),
    occurred_at    TEXT    NOT NULL                        -- = messages.created_at (decay clock)
);
CREATE INDEX idx_errors_category_time ON error_occurrences (category, occurred_at);
CREATE INDEX idx_errors_session ON error_occurrences (session_id);

CREATE TABLE expressions (
    id               INTEGER PRIMARY KEY,
    expression       TEXT NOT NULL CHECK (length(expression) BETWEEN 2 AND 100),  -- dictionary form
    norm             TEXT NOT NULL UNIQUE,                 -- casefolded, collapsed spaces
    meaning_fr       TEXT CHECK (meaning_fr IS NULL OR length(meaning_fr) <= 300),
    example          TEXT CHECK (example IS NULL OR length(example) <= 300),
    -- derived from expression_uses, recomputed in the same transaction: never edited by hand
    status           TEXT NOT NULL DEFAULT 'introduced'
                     CHECK (status IN ('introduced', 'practicing', 'acquired')),
    first_session_id INTEGER NOT NULL REFERENCES sessions (id),
    created_at       TEXT NOT NULL,
    updated_at       TEXT NOT NULL
);
CREATE INDEX idx_expressions_status ON expressions (status, updated_at);

CREATE TABLE expression_uses (
    id            INTEGER PRIMARY KEY,
    expression_id INTEGER NOT NULL REFERENCES expressions (id),
    session_id    INTEGER NOT NULL REFERENCES sessions (id),
    message_id    INTEGER REFERENCES messages (id),
    kind          TEXT NOT NULL CHECK (kind IN ('introduced', 'reused')),  -- Octavia / learner
    excerpt       TEXT NOT NULL CHECK (length(excerpt) BETWEEN 1 AND 300),
    used_at       TEXT NOT NULL,
    UNIQUE (expression_id, session_id, kind)
);
CREATE INDEX idx_expression_uses_session ON expression_uses (session_id);

CREATE TABLE personal_facts (
    id                 INTEGER PRIMARY KEY,
    fact               TEXT NOT NULL CHECK (length(fact) BETWEEN 3 AND 300),
    status             TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'retired')),
    follow_up_on       TEXT CHECK (follow_up_on IS NULL
                           OR follow_up_on GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
    source_session_id  INTEGER NOT NULL REFERENCES sessions (id),
    updated_session_id INTEGER NOT NULL REFERENCES sessions (id),
    created_at         TEXT NOT NULL,
    updated_at         TEXT NOT NULL
);
CREATE INDEX idx_facts_status ON personal_facts (status, follow_up_on);

-- Computed locally in Python (not by the LLM).
CREATE TABLE session_metrics (
    session_id             INTEGER PRIMARY KEY REFERENCES sessions (id),
    run_id                 INTEGER REFERENCES analyst_runs (id),
    user_messages          INTEGER NOT NULL CHECK (user_messages >= 0),
    user_words             INTEGER NOT NULL CHECK (user_words >= 0),
    error_count            INTEGER CHECK (error_count IS NULL OR error_count >= 0),  -- NULL = not analysed
    errors_per_100_words   REAL    CHECK (errors_per_100_words IS NULL OR errors_per_100_words >= 0),
    mattr                  REAL    CHECK (mattr IS NULL OR mattr BETWEEN 0 AND 1),
    mattr_window           INTEGER,
    french_share           REAL    NOT NULL CHECK (french_share BETWEEN 0 AND 1),
    expressions_introduced INTEGER NOT NULL DEFAULT 0,
    expressions_reused     INTEGER NOT NULL DEFAULT 0,
    computed_at            TEXT    NOT NULL
);
