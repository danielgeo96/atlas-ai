CREATE TABLE IF NOT EXISTS provider_quota (
  provider TEXT PRIMARY KEY,
  day TEXT NOT NULL,
  attempts INTEGER NOT NULL CHECK (attempts >= 0),
  retry_at INTEGER NOT NULL DEFAULT 0,
  lease_until INTEGER NOT NULL DEFAULT 0,
  lease_id TEXT NOT NULL DEFAULT '',
  failures INTEGER NOT NULL DEFAULT 0
);
