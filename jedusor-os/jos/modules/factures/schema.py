"""Schéma SQLite du module Factures.

Montants en centimes entiers (INTEGER), quantités / taux / remises en texte décimal ("1.5", "5.5").
Les triggers garantissent au niveau de la base qu'un document numéroté (validé) n'est plus modifiable :
on le corrige par un avoir.
"""

SCHEMA = """
CREATE TABLE IF NOT EXISTS factures_clients (
  id            INTEGER PRIMARY KEY,
  kind          TEXT NOT NULL DEFAULT 'particulier' CHECK (kind IN ('particulier', 'pro')),
  name          TEXT NOT NULL,
  contact       TEXT NOT NULL DEFAULT '',
  email         TEXT NOT NULL DEFAULT '',
  phone         TEXT NOT NULL DEFAULT '',
  address       TEXT NOT NULL DEFAULT '',
  postcode      TEXT NOT NULL DEFAULT '',
  city          TEXT NOT NULL DEFAULT '',
  country       TEXT NOT NULL DEFAULT 'France',
  siren         TEXT NOT NULL DEFAULT '',
  siret         TEXT NOT NULL DEFAULT '',
  vat_number    TEXT NOT NULL DEFAULT '',
  delivery_address TEXT NOT NULL DEFAULT '',
  notes         TEXT NOT NULL DEFAULT '',
  external_ref  TEXT,
  created_at    TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
  updated_at    TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
CREATE INDEX IF NOT EXISTS factures_clients_ext ON factures_clients(external_ref);

CREATE TABLE IF NOT EXISTS factures_catalog (
  id               INTEGER PRIMARY KEY,
  name             TEXT NOT NULL,
  description      TEXT NOT NULL DEFAULT '',
  unit_price_cents INTEGER NOT NULL DEFAULT 0,
  unit             TEXT NOT NULL DEFAULT 'unité',
  nature           TEXT NOT NULL DEFAULT 'bnc' CHECK (nature IN ('vente', 'bic', 'bnc')),
  vat_rate         TEXT NOT NULL DEFAULT '20',
  active           INTEGER NOT NULL DEFAULT 1,
  position         INTEGER NOT NULL DEFAULT 0,
  created_at       TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS factures_documents (
  id               INTEGER PRIMARY KEY,
  type             TEXT NOT NULL CHECK (type IN ('devis', 'facture', 'avoir')),
  kind             TEXT NOT NULL DEFAULT 'standard' CHECK (kind IN ('standard', 'acompte', 'solde')),
  number           TEXT UNIQUE,
  year             INTEGER,
  seq              INTEGER,
  client_id        INTEGER REFERENCES factures_clients(id),
  source_id        INTEGER REFERENCES factures_documents(id),
  subject          TEXT NOT NULL DEFAULT '',
  issue_date       TEXT,
  due_date         TEXT,
  valid_until      TEXT,
  service_date     TEXT,
  service_end      TEXT,
  delivery_address TEXT NOT NULL DEFAULT '',
  notes            TEXT NOT NULL DEFAULT '',
  vat_regime       TEXT NOT NULL DEFAULT 'franchise' CHECK (vat_regime IN ('franchise', 'assujetti')),
  deposit_pct      TEXT,
  total_ht_cents   INTEGER NOT NULL DEFAULT 0,
  total_tva_cents  INTEGER NOT NULL DEFAULT 0,
  total_ttc_cents  INTEGER NOT NULL DEFAULT 0,
  issuer_json      TEXT,
  client_json      TEXT,
  validated_at     TEXT,
  sent_at          TEXT,
  decision         TEXT CHECK (decision IN ('accepte', 'refuse')),
  decided_at       TEXT,
  created_at       TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
  updated_at       TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
  UNIQUE (type, year, seq)
);
CREATE INDEX IF NOT EXISTS factures_documents_source ON factures_documents(source_id);
CREATE INDEX IF NOT EXISTS factures_documents_client ON factures_documents(client_id);

CREATE TABLE IF NOT EXISTS factures_lines (
  id               INTEGER PRIMARY KEY,
  document_id      INTEGER NOT NULL REFERENCES factures_documents(id) ON DELETE CASCADE,
  position         INTEGER NOT NULL DEFAULT 0,
  catalog_id       INTEGER,
  label            TEXT NOT NULL,
  description      TEXT NOT NULL DEFAULT '',
  quantity         TEXT NOT NULL DEFAULT '1',
  unit             TEXT NOT NULL DEFAULT '',
  unit_price_cents INTEGER NOT NULL DEFAULT 0,
  discount_pct     TEXT NOT NULL DEFAULT '0',
  vat_rate         TEXT NOT NULL DEFAULT '0',
  nature           TEXT NOT NULL DEFAULT 'bnc' CHECK (nature IN ('vente', 'bic', 'bnc')),
  total_ht_cents   INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS factures_lines_doc ON factures_lines(document_id);

CREATE TABLE IF NOT EXISTS factures_payments (
  id            INTEGER PRIMARY KEY,
  document_id   INTEGER NOT NULL REFERENCES factures_documents(id),
  paid_on       TEXT NOT NULL,
  amount_cents  INTEGER NOT NULL CHECK (amount_cents > 0),
  method        TEXT NOT NULL,
  reference     TEXT NOT NULL DEFAULT '',
  note          TEXT NOT NULL DEFAULT '',
  created_at    TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
CREATE INDEX IF NOT EXISTS factures_payments_doc ON factures_payments(document_id);
CREATE INDEX IF NOT EXISTS factures_payments_date ON factures_payments(paid_on);

-- Immutabilité : un document numéroté ne se supprime pas et son contenu ne change plus.
CREATE TRIGGER IF NOT EXISTS factures_doc_no_delete
BEFORE DELETE ON factures_documents WHEN OLD.number IS NOT NULL
BEGIN SELECT RAISE(ABORT, 'Document validé : suppression interdite'); END;

CREATE TRIGGER IF NOT EXISTS factures_doc_frozen
BEFORE UPDATE ON factures_documents WHEN OLD.number IS NOT NULL AND (
  NEW.number IS NOT OLD.number OR NEW.type IS NOT OLD.type OR NEW.kind IS NOT OLD.kind
  OR NEW.year IS NOT OLD.year OR NEW.seq IS NOT OLD.seq
  OR NEW.client_id IS NOT OLD.client_id OR NEW.source_id IS NOT OLD.source_id
  OR NEW.subject IS NOT OLD.subject OR NEW.issue_date IS NOT OLD.issue_date
  OR NEW.due_date IS NOT OLD.due_date OR NEW.valid_until IS NOT OLD.valid_until
  OR NEW.service_date IS NOT OLD.service_date OR NEW.service_end IS NOT OLD.service_end
  OR NEW.delivery_address IS NOT OLD.delivery_address OR NEW.notes IS NOT OLD.notes
  OR NEW.vat_regime IS NOT OLD.vat_regime OR NEW.deposit_pct IS NOT OLD.deposit_pct
  OR NEW.total_ht_cents IS NOT OLD.total_ht_cents OR NEW.total_tva_cents IS NOT OLD.total_tva_cents
  OR NEW.total_ttc_cents IS NOT OLD.total_ttc_cents
  OR NEW.issuer_json IS NOT OLD.issuer_json OR NEW.client_json IS NOT OLD.client_json
  OR NEW.validated_at IS NOT OLD.validated_at)
BEGIN SELECT RAISE(ABORT, 'Document validé : modification interdite (corriger par un avoir)'); END;

CREATE TRIGGER IF NOT EXISTS factures_line_frozen_insert
BEFORE INSERT ON factures_lines
WHEN (SELECT number FROM factures_documents WHERE id = NEW.document_id) IS NOT NULL
BEGIN SELECT RAISE(ABORT, 'Document validé : lignes non modifiables'); END;

CREATE TRIGGER IF NOT EXISTS factures_line_frozen_update
BEFORE UPDATE ON factures_lines
WHEN (SELECT number FROM factures_documents WHERE id = OLD.document_id) IS NOT NULL
BEGIN SELECT RAISE(ABORT, 'Document validé : lignes non modifiables'); END;

CREATE TRIGGER IF NOT EXISTS factures_line_frozen_delete
BEFORE DELETE ON factures_lines
WHEN (SELECT number FROM factures_documents WHERE id = OLD.document_id) IS NOT NULL
BEGIN SELECT RAISE(ABORT, 'Document validé : lignes non modifiables'); END;
"""
