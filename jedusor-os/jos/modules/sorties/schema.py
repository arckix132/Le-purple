"""Schéma SQLite du module Sorties (tables préfixées `sorties_`)."""

SCHEMA = """
CREATE TABLE IF NOT EXISTS sorties_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS sorties_tracks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    main_artists TEXT NOT NULL DEFAULT '',
    feat_artists TEXT NOT NULL DEFAULT '',
    producers TEXT NOT NULL DEFAULT '',
    bpm REAL,
    musical_key TEXT NOT NULL DEFAULT '',
    duration_sec INTEGER,
    status TEXT NOT NULL DEFAULT 'idee',
    isrc TEXT NOT NULL DEFAULT '',
    release_date TEXT,
    distributor TEXT NOT NULL DEFAULT '',
    spotify_url TEXT NOT NULL DEFAULT '',
    apple_url TEXT NOT NULL DEFAULT '',
    youtube_url TEXT NOT NULL DEFAULT '',
    deezer_url TEXT NOT NULL DEFAULT '',
    master_path TEXT NOT NULL DEFAULT '',
    instru_path TEXT NOT NULL DEFAULT '',
    stems_path TEXT NOT NULL DEFAULT '',
    cover_path TEXT NOT NULL DEFAULT '',
    lyrics TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    split_date TEXT,
    split_instrumental INTEGER NOT NULL DEFAULT 0,
    epk_hidden INTEGER NOT NULL DEFAULT 0,
    seed_key TEXT UNIQUE,
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
CREATE INDEX IF NOT EXISTS sorties_tracks_status ON sorties_tracks(status);

CREATE TABLE IF NOT EXISTS sorties_projects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT 'single',
    artists TEXT NOT NULL DEFAULT '',
    release_date TEXT,
    distributor TEXT NOT NULL DEFAULT '',
    upc TEXT NOT NULL DEFAULT '',
    cover_path TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    seed_key TEXT UNIQUE,
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS sorties_project_tracks (
    project_id INTEGER NOT NULL REFERENCES sorties_projects(id) ON DELETE CASCADE,
    track_id INTEGER NOT NULL REFERENCES sorties_tracks(id) ON DELETE CASCADE,
    position INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (project_id, track_id)
);

CREATE TABLE IF NOT EXISTS sorties_contributors (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    track_id INTEGER NOT NULL REFERENCES sorties_tracks(id) ON DELETE CASCADE,
    legal_name TEXT NOT NULL DEFAULT '',
    artist_name TEXT NOT NULL DEFAULT '',
    roles TEXT NOT NULL DEFAULT '',
    pro TEXT NOT NULL DEFAULT '',
    ipi TEXT NOT NULL DEFAULT '',
    email TEXT NOT NULL DEFAULT '',
    lyrics_share REAL NOT NULL DEFAULT 0,
    music_share REAL NOT NULL DEFAULT 0,
    master_share REAL NOT NULL DEFAULT 0,
    position INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS sorties_contributors_track ON sorties_contributors(track_id);

CREATE TABLE IF NOT EXISTS sorties_templates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    is_default INTEGER NOT NULL DEFAULT 0,
    seed_key TEXT UNIQUE,
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS sorties_template_tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    template_id INTEGER NOT NULL REFERENCES sorties_templates(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT 'Organisation',
    offset_days INTEGER NOT NULL DEFAULT 0,
    span_days INTEGER NOT NULL DEFAULT 1,
    note TEXT NOT NULL DEFAULT '',
    position INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS sorties_plans (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    track_id INTEGER REFERENCES sorties_tracks(id) ON DELETE CASCADE,
    project_id INTEGER REFERENCES sorties_projects(id) ON DELETE CASCADE,
    release_date TEXT NOT NULL,
    template_name TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS sorties_tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    plan_id INTEGER NOT NULL REFERENCES sorties_plans(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT 'Organisation',
    offset_days INTEGER NOT NULL DEFAULT 0,
    span_days INTEGER NOT NULL DEFAULT 1,
    due_date TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'a_faire',
    note TEXT NOT NULL DEFAULT '',
    position INTEGER NOT NULL DEFAULT 0,
    done_at TEXT,
    updated_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
CREATE INDEX IF NOT EXISTS sorties_tasks_plan ON sorties_tasks(plan_id);
CREATE INDEX IF NOT EXISTS sorties_tasks_due ON sorties_tasks(due_date, status);

CREATE TABLE IF NOT EXISTS sorties_licenses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    direction TEXT NOT NULL DEFAULT 'vente',
    license_type TEXT NOT NULL DEFAULT 'mp3',
    beat_title TEXT NOT NULL,
    track_id INTEGER REFERENCES sorties_tracks(id) ON DELETE SET NULL,
    producer_legal TEXT NOT NULL DEFAULT '',
    producer_artist TEXT NOT NULL DEFAULT '',
    producer_email TEXT NOT NULL DEFAULT '',
    producer_address TEXT NOT NULL DEFAULT '',
    licensee_legal TEXT NOT NULL DEFAULT '',
    licensee_artist TEXT NOT NULL DEFAULT '',
    licensee_email TEXT NOT NULL DEFAULT '',
    licensee_address TEXT NOT NULL DEFAULT '',
    price REAL NOT NULL DEFAULT 0,
    stream_limit INTEGER,
    sales_limit INTEGER,
    video_limit INTEGER,
    radio INTEGER NOT NULL DEFAULT 0,
    credit_text TEXT NOT NULL DEFAULT '',
    producer_music_share REAL NOT NULL DEFAULT 50,
    producer_publishing_share REAL NOT NULL DEFAULT 0,
    producer_master_share REAL NOT NULL DEFAULT 0,
    duration_years INTEGER,
    territory TEXT NOT NULL DEFAULT 'Monde entier',
    effective_date TEXT,
    extra_clauses TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
"""
