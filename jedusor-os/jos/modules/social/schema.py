"""Tables du module Réseaux (préfixe social_)."""

SCHEMA = """
CREATE TABLE IF NOT EXISTS social_accounts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  platform TEXT NOT NULL,
  handle TEXT NOT NULL,
  label TEXT NOT NULL DEFAULT '',
  color TEXT NOT NULL DEFAULT '',
  client_of TEXT NOT NULL DEFAULT '',
  external_id TEXT NOT NULL DEFAULT '',
  token TEXT NOT NULL DEFAULT '',
  mode TEXT NOT NULL DEFAULT 'auto',
  is_demo INTEGER NOT NULL DEFAULT 0,
  archived INTEGER NOT NULL DEFAULT 0,
  last_sync_at TEXT,
  last_error TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS social_snapshots (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  account_id INTEGER NOT NULL REFERENCES social_accounts(id) ON DELETE CASCADE,
  day TEXT NOT NULL,
  followers INTEGER,
  total_views INTEGER,
  views_day INTEGER,
  posts_count INTEGER,
  reach INTEGER,
  engagement REAL,
  source TEXT NOT NULL DEFAULT 'manuel',
  updated_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
  UNIQUE (account_id, day)
);
CREATE INDEX IF NOT EXISTS social_snapshots_day ON social_snapshots(account_id, day);

CREATE TABLE IF NOT EXISTS social_posts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  account_id INTEGER NOT NULL REFERENCES social_accounts(id) ON DELETE CASCADE,
  external_id TEXT NOT NULL,
  published_at TEXT,
  kind TEXT NOT NULL DEFAULT 'video',
  caption TEXT NOT NULL DEFAULT '',
  url TEXT NOT NULL DEFAULT '',
  thumbnail TEXT NOT NULL DEFAULT '',
  views INTEGER,
  likes INTEGER,
  comments INTEGER,
  shares INTEGER,
  saves INTEGER,
  reach INTEGER,
  duration_s INTEGER,
  avg_watch_s REAL,
  retention_pct REAL,
  source TEXT NOT NULL DEFAULT 'manuel',
  updated_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
  UNIQUE (account_id, external_id)
);
CREATE INDEX IF NOT EXISTS social_posts_date ON social_posts(account_id, published_at);

CREATE TABLE IF NOT EXISTS social_post_stats (
  post_id INTEGER NOT NULL REFERENCES social_posts(id) ON DELETE CASCADE,
  day TEXT NOT NULL,
  views INTEGER,
  likes INTEGER,
  comments INTEGER,
  shares INTEGER,
  saves INTEGER,
  PRIMARY KEY (post_id, day)
);

CREATE TABLE IF NOT EXISTS social_ideas (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  kind TEXT NOT NULL DEFAULT 'idee',
  text TEXT NOT NULL,
  pillar TEXT NOT NULL DEFAULT '',
  target TEXT NOT NULL DEFAULT '',
  notes TEXT NOT NULL DEFAULT '',
  favorite INTEGER NOT NULL DEFAULT 0,
  used INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS social_plans (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  account_id INTEGER REFERENCES social_accounts(id) ON DELETE SET NULL,
  title TEXT NOT NULL DEFAULT '',
  format TEXT NOT NULL DEFAULT 'reel',
  hook TEXT NOT NULL DEFAULT '',
  caption TEXT NOT NULL DEFAULT '',
  hashtags TEXT NOT NULL DEFAULT '',
  pillar TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL DEFAULT 'idee',
  plan_day TEXT,
  plan_time TEXT,
  post_id INTEGER REFERENCES social_posts(id) ON DELETE SET NULL,
  post_url TEXT NOT NULL DEFAULT '',
  idea_id INTEGER REFERENCES social_ideas(id) ON DELETE SET NULL,
  notes TEXT NOT NULL DEFAULT '',
  is_demo INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
  updated_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
CREATE INDEX IF NOT EXISTS social_plans_day ON social_plans(plan_day);

CREATE TABLE IF NOT EXISTS social_reports (
  account_id INTEGER NOT NULL REFERENCES social_accounts(id) ON DELETE CASCADE,
  month TEXT NOT NULL,
  summary TEXT NOT NULL DEFAULT '',
  recommendations TEXT NOT NULL DEFAULT '',
  goals TEXT NOT NULL DEFAULT '',
  updated_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
  PRIMARY KEY (account_id, month)
);

CREATE TABLE IF NOT EXISTS social_sync_log (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  account_id INTEGER REFERENCES social_accounts(id) ON DELETE CASCADE,
  at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
  ok INTEGER NOT NULL,
  trigger TEXT NOT NULL DEFAULT 'manuel',
  message TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS social_meta (
  key TEXT PRIMARY KEY,
  value TEXT
);
"""
