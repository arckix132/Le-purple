"""Fichiers produits : PDF (Factur-X pour factures et avoirs validés), XML CII, archives.

À la validation, le PDF définitif est archivé dans ~/JedusorOS/factures/archives/<année>/<numéro>.pdf
(avec le XML à côté) : c'est cette pièce qui est ensuite servie, même si les réglages changent.
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from jos import config

from . import facturx, pdf
from .mentions import build_view
from .service import get_document

log = logging.getLogger("jos.factures")


def archive_dir() -> Path:
    path = config.module_dir("factures") / "archives"
    path.mkdir(parents=True, exist_ok=True)
    return path


def archive_path(doc: dict[str, Any], ext: str = "pdf") -> Path | None:
    if not doc.get("number"):
        return None
    return archive_dir() / str(doc["year"]) / f"{doc['number']}.{ext}"


def xml_for(doc: dict[str, Any]) -> bytes:
    return facturx.build_xml(doc)


def generate_pdf(doc: dict[str, Any]) -> tuple[bytes, bool]:
    """Renvoie (pdf, est_facturx)."""
    plain = pdf.render_pdf(build_view(doc))
    if not doc.get("number") or doc["type"] not in ("facture", "avoir"):
        return plain, False
    xml = xml_for(doc)
    ok, message = facturx.check_xml(xml)
    if not ok:
        log.error("XML Factur-X invalide pour %s : %s", doc["number"], message)
        return plain, False
    try:
        out = facturx.embed(plain, xml, doc)
        return out, out is not plain and facturx.available()
    except Exception:
        log.exception("Génération Factur-X impossible pour %s", doc["number"])
        return plain, False


def archive(doc_id: int) -> Path | None:
    doc = get_document(doc_id)
    path = archive_path(doc)
    if not path or path.exists():
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    data, _ = generate_pdf(doc)
    path.write_bytes(data)
    if doc["type"] in ("facture", "avoir"):
        path.with_suffix(".xml").write_bytes(xml_for(doc))
    return path


def document_pdf(doc_id: int) -> tuple[bytes, str]:
    """PDF à télécharger : l'archive si elle existe, sinon un rendu à la volée (brouillon = filigrane)."""
    doc = get_document(doc_id)
    path = archive_path(doc)
    if path and path.exists():
        return path.read_bytes(), path.name
    if path:
        try:
            archive(doc_id)
            return path.read_bytes(), path.name
        except OSError:
            log.exception("Archive impossible, rendu direct")
    data, _ = generate_pdf(doc)
    return data, build_view(doc)["filename"]
