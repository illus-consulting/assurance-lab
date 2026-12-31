CREATE TABLE accounts (
  account_id TEXT PRIMARY KEY,
  email TEXT,
  display_name TEXT,
  created_at TIMESTAMP
);

CREATE TABLE preferences (
  account_id TEXT,
  units TEXT
);
