"""Tables du module (préfixe beats_)."""

SCHEMA = """
CREATE TABLE IF NOT EXISTS beats_tracks (
    id              INTEGER PRIMARY KEY,
    path            TEXT NOT NULL UNIQUE,         -- chemin absolu du fichier audio
    managed         INTEGER NOT NULL DEFAULT 1,   -- 1 = fichier rangé par l'app (bibliothèque), 0 = simple référence
    origin          TEXT NOT NULL DEFAULT 'youtube',  -- youtube | digger | import | dossier
    title           TEXT NOT NULL DEFAULT '',
    channel         TEXT,
    channel_url     TEXT,
    url             TEXT,
    video_id        TEXT,
    views           INTEGER,
    upload_date     TEXT,                          -- AAAA-MM-JJ
    thumbnail       TEXT,
    duration        REAL,
    file_size       INTEGER,
    bpm             REAL,
    bpm_alt         REAL,
    bpm_confidence  REAL,
    key_tonic       INTEGER,
    key_mode        TEXT,
    key_confidence  REAL,
    camelot         TEXT,
    loudness        REAL,
    loudness_unit   TEXT,
    energy          INTEGER,
    peaks           TEXT,                          -- JSON : ~600 pics normalisés
    analysis_status TEXT NOT NULL DEFAULT 'pending',  -- pending | done | error
    analysis_error  TEXT,
    analyzed_at     TEXT,
    favorite        INTEGER NOT NULL DEFAULT 0,
    rating          INTEGER NOT NULL DEFAULT 0,
    status          TEXT NOT NULL DEFAULT 'a_ecouter', -- a_ecouter | gardee | ecartee | utilisee
    tags            TEXT NOT NULL DEFAULT '',      -- "dark, piano"
    notes           TEXT NOT NULL DEFAULT '',
    added_at        TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    updated_at      TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
CREATE INDEX IF NOT EXISTS beats_tracks_video ON beats_tracks(video_id);
CREATE INDEX IF NOT EXISTS beats_tracks_status ON beats_tracks(status);

CREATE TABLE IF NOT EXISTS beats_jobs (
    id            INTEGER PRIMARY KEY,
    kind          TEXT NOT NULL,                  -- download | analyze
    target        TEXT NOT NULL,                  -- URL ou chemin
    title         TEXT,
    status        TEXT NOT NULL DEFAULT 'queued', -- queued | running | done | error | cancelled
    progress      REAL NOT NULL DEFAULT 0,
    message       TEXT,
    options       TEXT NOT NULL DEFAULT '{}',     -- JSON (format, origine, dossier…)
    track_id      INTEGER,
    item_id       INTEGER,                         -- beats_selection_items.id si issu du digger
    pid           INTEGER,                         -- process qui exécute le job
    created_at    TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    started_at    TEXT,
    finished_at   TEXT
);
CREATE INDEX IF NOT EXISTS beats_jobs_status ON beats_jobs(status);

CREATE TABLE IF NOT EXISTS beats_sources (
    id          INTEGER PRIMARY KEY,
    kind        TEXT NOT NULL,                    -- query | channel
    value       TEXT NOT NULL,
    label       TEXT NOT NULL DEFAULT '',
    favorite    INTEGER NOT NULL DEFAULT 0,       -- bonus « chaîne favorite »
    enabled     INTEGER NOT NULL DEFAULT 1,
    last_run_at TEXT,
    last_count  INTEGER,
    created_at  TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    UNIQUE(kind, value)
);

CREATE TABLE IF NOT EXISTS beats_selections (
    id          INTEGER PRIMARY KEY,
    day         TEXT NOT NULL UNIQUE,             -- AAAA-MM-JJ
    status      TEXT NOT NULL DEFAULT 'running',  -- running | done | error
    message     TEXT,
    stats       TEXT NOT NULL DEFAULT '{}',       -- JSON : candidats, filtrés…
    created_at  TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    finished_at TEXT
);

CREATE TABLE IF NOT EXISTS beats_selection_items (
    id           INTEGER PRIMARY KEY,
    selection_id INTEGER NOT NULL REFERENCES beats_selections(id) ON DELETE CASCADE,
    rank         INTEGER NOT NULL,
    video_id     TEXT NOT NULL,
    title        TEXT NOT NULL,
    channel      TEXT,
    channel_url  TEXT,
    url          TEXT NOT NULL,
    thumbnail    TEXT,
    duration     REAL,
    views        INTEGER,
    upload_date  TEXT,
    source       TEXT,                             -- libellé de la source qui l'a trouvé
    score        REAL NOT NULL DEFAULT 0,
    reasons      TEXT NOT NULL DEFAULT '[]',       -- JSON : [{"label", "points"}]
    track_id     INTEGER REFERENCES beats_tracks(id) ON DELETE SET NULL,
    decision     TEXT                              -- gardee | ecartee
);
CREATE INDEX IF NOT EXISTS beats_items_sel ON beats_selection_items(selection_id);

CREATE TABLE IF NOT EXISTS beats_seen (
    video_id   TEXT PRIMARY KEY,
    seen_at    TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS beats_folders (
    id           INTEGER PRIMARY KEY,
    path         TEXT NOT NULL UNIQUE,
    watched      INTEGER NOT NULL DEFAULT 1,
    last_scan_at TEXT,
    last_count   INTEGER,
    created_at   TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
"""
