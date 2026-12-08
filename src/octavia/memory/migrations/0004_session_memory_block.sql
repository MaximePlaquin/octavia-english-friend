-- 0004: V1c. The learner's memory as Octavia sees it, frozen ONCE per session (ADR-018).
-- Computed at the session's first message, then sent identically on every turn (prompt cache).
-- NULL = not computed yet.
ALTER TABLE sessions ADD COLUMN memory_block TEXT;
