-- 0005: V2b. Read-aloud pronunciation drills (ADR-020).
-- Kept apart from messages/sessions: read-aloud sentences must not reach the analyst.
-- Weakness per sound is computed at read time from pronunciation_sound_results, with decay
-- (like ADR-017): nothing aggregated is stored.

CREATE TABLE pronunciation_drills (
    id               INTEGER PRIMARY KEY,
    channel          TEXT    NOT NULL CHECK (channel IN ('telegram', 'cli')),
    status           TEXT    NOT NULL DEFAULT 'active'
                             CHECK (status IN ('active', 'done', 'stopped', 'expired')),
    end_reason       TEXT,              -- user_stop | new_session | off_target | ttl | round_done
    requested_sound  TEXT,              -- /pronounce th → 'th_voiceless'; NULL = automatic
    sentence_id      TEXT    NOT NULL,  -- current item (id in sentences.toml)
    item_index       INTEGER NOT NULL DEFAULT 1 CHECK (item_index >= 1),
    round_size       INTEGER NOT NULL CHECK (round_size BETWEEN 1 AND 10),
    tries_on_item    INTEGER NOT NULL DEFAULT 0 CHECK (tries_on_item >= 0),
    misreads_on_item INTEGER NOT NULL DEFAULT 0 CHECK (misreads_on_item >= 0),
    started_at       TEXT    NOT NULL,
    last_activity_at TEXT    NOT NULL,
    ended_at         TEXT
);
-- At most one active drill per channel, enforced by the DB.
CREATE UNIQUE INDEX ux_pron_drills_active ON pronunciation_drills (channel)
    WHERE status = 'active';

CREATE TABLE pronunciation_attempts (
    id              INTEGER PRIMARY KEY,
    drill_id        INTEGER NOT NULL REFERENCES pronunciation_drills (id),
    sentence_id     TEXT    NOT NULL,
    sentence_text   TEXT    NOT NULL,   -- snapshot: the bank may change
    item_index      INTEGER NOT NULL,
    try_no          INTEGER NOT NULL CHECK (try_no >= 1),
    outcome         TEXT    NOT NULL CHECK (outcome IN ('assessed', 'misread', 'off_target')),
    score           REAL    CHECK (score IS NULL OR score BETWEEN 0 AND 1),
    passed          INTEGER CHECK (passed IS NULL OR passed IN (0, 1)),
    similarity      REAL,               -- Whisper's words vs the sentence (0..1)
    expected_phones TEXT,               -- kept to calibrate thresholds later
    heard_phones    TEXT,
    transcript      TEXT,
    audio_s         REAL,
    model           TEXT,
    analysis_ms     INTEGER,
    created_at      TEXT    NOT NULL
);
CREATE INDEX idx_pron_attempts_drill ON pronunciation_attempts (drill_id, item_index);
CREATE INDEX idx_pron_attempts_time ON pronunciation_attempts (created_at);

-- One row per tracked sound in an assessed attempt (an opportunity: ok or missed).
-- No CHECK on `sound`: the list lives in confusions.toml and evolves without migrations.
CREATE TABLE pronunciation_sound_results (
    id          INTEGER PRIMARY KEY,
    attempt_id  INTEGER NOT NULL REFERENCES pronunciation_attempts (id),
    sound       TEXT    NOT NULL,
    word        TEXT    NOT NULL,
    ok          INTEGER NOT NULL CHECK (ok IN (0, 1)),
    heard       TEXT,
    reported    INTEGER NOT NULL DEFAULT 0 CHECK (reported IN (0, 1)),
    occurred_at TEXT    NOT NULL
);
CREATE INDEX idx_pron_results_sound_time ON pronunciation_sound_results (sound, occurred_at);
