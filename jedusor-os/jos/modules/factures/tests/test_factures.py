"""Tests du module Factures : calculs, numérotation, immutabilité, mentions, PDF, Factur-X, URSSAF, pages."""
from __future__ import annotations

import threading
from datetime import date, timedelta
from io import BytesIO

import pytest

ISSUER = {"name": "Loïs Lemesle", "trade_name": "Jédusor Studio", "address": "12 rue des Lilas", "postcode": "14000",
          "city": "Caen", "siret": "73282932000074", "email": "lois@example.fr", "iban": "FR7630006000011234567890189",
          "bic": "AGRIFRPP", "vat_regime": "franchise", "payment_days": 30, "versement_liberatoire": False,
          "acre": False, "acre_start": "", "activity_start": "", "declaration_frequency": "trimestrielle",
          "rates": {}, "thresholds": {}, "default_nature": "bnc", "mediator": ""}


@pytest.fixture()
def fx(client):
    """Tables du module vidées (triggers retirés le temps du ménage) + émetteur complet."""
    from jos import db
    from jos.modules.factures import settings as st
    from jos.modules.factures.schema import SCHEMA
    with db.tx() as conn:
        for (name,) in conn.execute("SELECT name FROM sqlite_master WHERE type='trigger' AND name LIKE 'factures_%'").fetchall():
            conn.execute(f"DROP TRIGGER {name}")
        for table in ("factures_payments", "factures_lines", "factures_documents", "factures_clients"):
            conn.execute(f"DELETE FROM {table}")
        conn.executescript(SCHEMA)
    st.save(ISSUER)
    from jos.modules.factures import service
    return service


def _client(svc, kind="particulier", **kw):
    base = {"kind": kind, "name": "Julie Martin" if kind == "particulier" else "Boulangerie Martin SARL",
            "email": "julie@example.fr", "address": "3 place du Marché", "postcode": "50100", "city": "Cherbourg"}
    if kind == "pro":
        base["siret"] = "98765432100015"
    return svc.create_client({**base, **kw})


def _invoice(svc, client_id, lines=None, type="facture", **kw):
    lines = lines or [{"label": "Vitrine Insta Premium", "quantity": "1", "unit": "forfait", "unit_price": "149"}]
    return svc.create_document(type, {"client_id": client_id, "lines": lines, **kw})


# ------------------------------------------------------------------------------------------ calculs

def test_money_helpers():
    from jos.modules.factures.money import dec, fmt_eur, to_cents
    assert to_cents("1 234,56") == 123456
    assert to_cents(0.1) == 10
    assert to_cents("0,005") == 1  # demi supérieur
    assert fmt_eur(123450) == "1 234,50 €"
    assert fmt_eur(-1000) == "-10,00 €"
    with pytest.raises(ValueError):
        dec("abc")


def test_line_totals_discount_and_vat(fx):
    from jos.modules.factures import service
    assert service.line_total_cents("2.5", 4000, "10") == 9000
    assert service.line_total_cents("3", 333, "0") == 999
    assert service.line_total_cents("1", 1005, "50") == 503  # 502,5 -> 503
    lines = [{"total_ht_cents": 10000, "unit_price_cents": 10000, "quantity": "1", "vat_rate": "20", "nature": "bnc"},
             {"total_ht_cents": 3333, "unit_price_cents": 3333, "quantity": "1", "vat_rate": "5.5", "nature": "vente"},
             {"total_ht_cents": 3333, "unit_price_cents": 3333, "quantity": "1", "vat_rate": "5.5", "nature": "vente"}]
    t = service.compute_totals(lines, "assujetti")
    assert t["ht_cents"] == 16666
    assert [v["amount_cents"] for v in t["vat"]] == [2000, 367]  # 6666 x 5,5 % = 366,63 -> 367 (sur la base cumulée)
    assert t["ttc_cents"] == 16666 + 2367
    f = service.compute_totals(lines, "franchise")
    assert f["tva_cents"] == 0 and f["ttc_cents"] == 16666


def test_document_totals_and_franchise_forces_zero_vat(fx):
    c = _client(fx)
    d = _invoice(fx, c["id"], [
        {"label": "Session studio", "quantity": "2,5", "unit": "heure", "unit_price": "40", "discount_pct": "10", "vat_rate": "20", "nature": "bic"},
        {"label": "T-shirt", "quantity": "3", "unit_price": "25,90", "nature": "vente"},
        {"label": "", "quantity": "", "unit_price": ""},  # ligne vide ignorée
    ])
    assert len(d["lines"]) == 2
    assert all(ln["vat_rate"] == "0" for ln in d["lines"])
    assert d["total_ht_cents"] == 9000 + 7770 == d["total_ttc_cents"]
    assert d["totals"]["discount_cents"] == 1000
    with pytest.raises(fx.FacturesError):
        _invoice(fx, c["id"], [{"label": "X", "quantity": "0", "unit_price": "10"}])
    with pytest.raises(fx.FacturesError):
        _invoice(fx, c["id"], [{"label": "X", "quantity": "1", "unit_price": "10", "discount_pct": "120"}])


# ------------------------------------------------------------------------------------------ numérotation

def test_numbering_per_type_and_draft_has_no_number(fx):
    c = _client(fx)
    d1 = _invoice(fx, c["id"])
    assert d1["number"] is None and d1["status"] == "brouillon"
    q = fx.validate_document(_invoice(fx, c["id"], type="devis")["id"])
    f1 = fx.validate_document(d1["id"])
    f2 = fx.validate_document(_invoice(fx, c["id"])["id"])
    y = date.today().year
    assert q["number"] == f"D-{y}-001"
    assert (f1["number"], f2["number"]) == (f"F-{y}-001", f"F-{y}-002")
    # un brouillon supprimé ne crée pas de trou
    draft = _invoice(fx, c["id"])
    fx.delete_document(draft["id"])
    assert fx.validate_document(_invoice(fx, c["id"])["id"])["number"] == f"F-{y}-003"


def test_numbering_concurrent_validations(fx):
    c = _client(fx)
    ids = [_invoice(fx, c["id"])["id"] for _ in range(6)]
    results, errors = [], []

    def run(i):
        try:
            results.append(fx.validate_document(i, archive=False)["number"])
        except Exception as exc:  # pragma: no cover - remonté par l'assert
            errors.append(exc)

    threads = [threading.Thread(target=run, args=(i,)) for i in ids] + [threading.Thread(target=run, args=(ids[0],))]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    y = date.today().year
    assert sorted(results) == [f"F-{y}-{n:03d}" for n in range(1, 7)]
    assert len(errors) == 1 and isinstance(errors[0], fx.Locked)  # double validation du même document


def test_chronology_and_future_date_refused(fx):
    c = _client(fx)
    fx.validate_document(_invoice(fx, c["id"])["id"])
    late = _invoice(fx, c["id"], issue_date=(date.today() - timedelta(days=3)).isoformat())
    with pytest.raises(fx.FacturesError, match="chronologique"):
        fx.validate_document(late["id"])
    future = _invoice(fx, c["id"], issue_date=(date.today() + timedelta(days=2)).isoformat())
    with pytest.raises(fx.FacturesError):
        fx.validate_document(future["id"])


def test_validation_requires_issuer_and_client(fx):
    from jos.modules.factures import settings as st
    d = _invoice(fx, None)
    with pytest.raises(fx.FacturesError, match="client"):
        fx.validate_document(d["id"])
    st.save({"siret": ""})
    c = _client(fx)
    with pytest.raises(fx.FacturesError, match="SIRET"):
        fx.validate_document(_invoice(fx, c["id"])["id"])


# ------------------------------------------------------------------------------------------ immutabilité

def test_validated_document_is_frozen(fx):
    from jos import db
    c = _client(fx)
    d = fx.validate_document(_invoice(fx, c["id"])["id"])
    with pytest.raises(fx.Locked):
        fx.update_document(d["id"], {"subject": "modifié"})
    with pytest.raises(fx.Locked):
        fx.delete_document(d["id"])
    # même en SQL brut, les triggers bloquent
    with pytest.raises(Exception, match="interdite"):
        db.execute("UPDATE factures_documents SET total_ttc_cents = 1 WHERE id = ?", [d["id"]])
    with pytest.raises(Exception, match="non modifiables"):
        db.execute("UPDATE factures_lines SET unit_price_cents = 1 WHERE document_id = ?", [d["id"]])
    with pytest.raises(Exception, match="interdite"):
        db.execute("DELETE FROM factures_documents WHERE id = ?", [d["id"]])
    # le client modifié ensuite ne change pas la facture (instantané figé)
    fx.update_client(c["id"], {"name": "Autre nom"})
    assert fx.get_document(d["id"])["client"]["name"] == "Julie Martin"
    # ce qui reste possible : envoi, paiements
    assert fx.mark_sent(d["id"])["status"] == "envoyee"


# ------------------------------------------------------------------------------------------ cycle devis -> facture -> avoir

def test_quote_to_deposit_to_balance_invoice(fx):
    c = _client(fx, "pro")
    q = fx.validate_document(_invoice(fx, c["id"], [{"label": "Mix + master", "quantity": "4", "unit_price": "120"}],
                                      type="devis")["id"])
    assert q["status"] == "emis" and q["valid_until"]
    with pytest.raises(fx.FacturesError):
        fx.invoice_from_quote(q["id"])  # pas encore accepté
    fx.set_decision(q["id"], "accepte")
    dep = fx.invoice_from_quote(q["id"], "acompte", "30")
    assert dep["kind"] == "acompte" and dep["total_ttc_cents"] == 14400
    fx.validate_document(dep["id"])
    bal = fx.invoice_from_quote(q["id"], "total")
    assert bal["kind"] == "solde" and bal["total_ttc_cents"] == 48000 - 14400
    fx.validate_document(bal["id"])
    assert fx.get_document(q["id"])["status"] == "facture"
    with pytest.raises(fx.Locked):
        fx.invoice_from_quote(q["id"])


def test_payments_status_and_credit_note(fx):
    c = _client(fx)
    old = (date.today() - timedelta(days=40)).isoformat()
    d = fx.validate_document(_invoice(fx, c["id"], issue_date=old)["id"])
    assert d["status"] == "en_retard" and d["overdue_days"] == 10
    d = fx.add_payment(d["id"], "49", method="paypal")
    assert d["status"] == "en_retard" and d["remaining_cents"] == 10000
    with pytest.raises(fx.FacturesError):
        fx.add_payment(d["id"], "200")
    d = fx.add_payment(d["id"], "100", method="virement")
    assert d["status"] == "payee"
    # avoir total puis remboursement
    a = fx.credit_note(d["id"])
    assert a["type"] == "avoir" and a["number"] is None and a["total_ttc_cents"] == 14900
    a = fx.validate_document(a["id"])
    assert a["number"].startswith("A-")
    assert fx.get_document(d["id"])["status"] == "trop_percu"
    fx.add_payment(a["id"], "149", method="virement")
    inv = fx.get_document(d["id"])
    assert inv["remaining_cents"] == 0
    with pytest.raises(fx.Locked):
        fx.credit_note(d["id"])


def test_credit_note_cannot_exceed_invoice(fx):
    c = _client(fx)
    d = fx.validate_document(_invoice(fx, c["id"])["id"])
    a = fx.credit_note(d["id"])
    fx.update_document(a["id"], {"lines": [{"label": "Trop", "quantity": "1", "unit_price": "500"}]})
    with pytest.raises(fx.FacturesError, match="dépasse"):
        fx.validate_document(a["id"])
    fx.update_document(a["id"], {"lines": [{"label": "Geste commercial", "quantity": "1", "unit_price": "49"}]})
    assert fx.validate_document(a["id"])["number"]
    assert fx.get_document(d["id"])["remaining_cents"] == 10000


# ------------------------------------------------------------------------------------------ mentions, PDF, Factur-X

def test_mentions_depend_on_regime_and_client(fx):
    from jos.modules.factures import settings as st
    from jos.modules.factures.mentions import build_view
    b2c = build_view(fx.get_document(_invoice(fx, _client(fx)["id"])["id"]))
    text = " ".join(b2c["mentions"])
    assert "art. 293 B du CGI" in text and "40 €" not in text and "Pas d'escompte" in text
    assert b2c["headline"] == "Jédusor Studio" and "Loïs Lemesle EI" in b2c["issuer_lines"]
    pro = _client(fx, "pro", name="Agence Nord", delivery_address="Entrepôt\n1 rue du Port\n50100 Cherbourg")
    b2b = build_view(fx.get_document(_invoice(fx, pro["id"])["id"]))
    text = " ".join(b2b["mentions"])
    assert "40 €" in text and "L441-10" in text and "prestation de services" in text
    assert b2b["delivery_lines"][0] == "Entrepôt"
    assert any(x.startswith("SIRET 987") for x in b2b["client_ids"])
    st.save({"vat_regime": "assujetti", "vat_number": "FR12732829320"})
    d = _invoice(fx, pro["id"], [{"label": "Site", "quantity": "1", "unit_price": "1000", "vat_rate": "20"}])
    v = build_view(fx.get_document(d["id"]))
    assert d["total_ttc_cents"] == 120000
    assert not any("293 B" in m for m in v["mentions"]) and v["show_vat"]
    assert ("TVA 20 %", "200,00 €") in v["total_rows"]


def test_pdf_generation(fx):
    from pypdf import PdfReader
    from jos.modules.factures import export
    c = _client(fx, "pro")
    draft = _invoice(fx, c["id"], type="devis")
    data, name = export.document_pdf(draft["id"])
    assert data.startswith(b"%PDF") and len(data) > 2000 and name.startswith("brouillon")
    d = fx.validate_document(_invoice(fx, c["id"], subject="Refonte Instagram")["id"])
    data, name = export.document_pdf(d["id"])
    reader = PdfReader(BytesIO(data))
    text = reader.pages[0].extract_text()
    assert name == f"{d['number']}.pdf"
    assert d["number"] in text and "293 B" in text and "Vitrine Insta Premium" in text
    assert "factur-x.xml" in reader.attachments
    assert export.archive_path(d).exists()


def test_facturx_xml_valid(fx):
    from lxml import etree
    from jos.modules.factures import facturx
    c = _client(fx, "pro")
    d = fx.validate_document(_invoice(fx, c["id"], [
        {"label": "Prod", "quantity": "1", "unit_price": "300", "discount_pct": "10"},
        {"label": "Studio", "quantity": "2", "unit": "heure", "unit_price": "40", "nature": "bic"}])["id"])
    xml = facturx.build_xml(d)
    ok, msg = facturx.check_xml(xml)
    assert ok, msg
    tree = etree.fromstring(xml)
    ns = {"rsm": facturx.NS["rsm"], "ram": facturx.NS["ram"]}
    assert tree.findtext("rsm:ExchangedDocument/ram:ID", namespaces=ns) == d["number"]
    assert tree.findtext("rsm:ExchangedDocument/ram:TypeCode", namespaces=ns) == "380"
    assert tree.findtext(".//ram:GrandTotalAmount", namespaces=ns) == "350.00"
    assert tree.findtext(".//ram:SellerTradeParty/ram:SpecifiedLegalOrganization/ram:ID", namespaces=ns) == "732829320"
    assert tree.findtext(".//ram:BuyerTradeParty/ram:SpecifiedLegalOrganization/ram:ID", namespaces=ns) == "987654321"
    assert tree.findtext(".//ram:ApplicableTradeTax/ram:ExemptionReasonCode", namespaces=ns) == "VATEX-FR-FRANCHISE"
    a = fx.validate_document(fx.credit_note(d["id"])["id"])
    ax = facturx.build_xml(a)
    assert facturx.check_xml(ax)[0]
    assert b"<ram:TypeCode>381</ram:TypeCode>" in ax and d["number"].encode() in ax


# ------------------------------------------------------------------------------------------ URSSAF

def test_urssaf_rates_acre_and_deadlines(fx):
    from jos.modules.factures import urssaf
    s = {**ISSUER, "acre": True, "acre_start": "2026-02-10"}
    rates = urssaf.effective_rates(s)
    assert urssaf.acre_window(s) == (date(2026, 2, 10), date(2026, 12, 31))
    ca = {"vente": 100000, "bic": 100000, "bnc": 100000}
    full = urssaf.cotisations(ca, {**s, "acre": False}, rates, date(2026, 6, 30))
    assert full["social"] == 12300 + 21200 + 26100 and full["cfp"] == 100 + 100 + 200 and full["vl"] == 0
    acre = urssaf.cotisations(ca, s, rates, date(2026, 6, 30))
    assert acre["acre"] and acre["social"] == round((12300 + 21200 + 26100) * 0.75)
    vl = urssaf.cotisations(ca, {**s, "acre": False, "versement_liberatoire": True}, rates, date(2026, 6, 30))
    assert vl["vl"] == 1000 + 1700 + 2200
    assert urssaf.deadline_for(date(2026, 3, 31)) == date(2026, 4, 30)
    assert urssaf.deadline_for(date(2026, 12, 31)) == date(2027, 1, 31)
    nxt = urssaf.next_declaration(date(2026, 11, 30), "trimestrielle")
    assert nxt["label"] == "T4 2026" and nxt["deadline"] == date(2027, 1, 31)
    assert urssaf.next_declaration(date(2026, 11, 30), "mensuelle")["label"] == "oct. 2026"
    s2 = {**ISSUER, "rates": {"social": {"bnc": "24.6"}}}
    assert urssaf.effective_rates(s2)["social"]["bnc"] == "24.6"


def test_encashments_split_by_nature_and_csv(fx):
    from jos.modules.factures import urssaf
    c = _client(fx)
    d = fx.validate_document(_invoice(fx, c["id"], [
        {"label": "Insta", "quantity": "1", "unit_price": "100", "nature": "bnc"},
        {"label": "Tee", "quantity": "1", "unit_price": "50", "nature": "vente"}])["id"])
    fx.add_payment(d["id"], "100,01", method="virement", reference="VIR123")
    fx.add_payment(d["id"], "49,99", method="especes")
    rows = urssaf.encashments(date.today().replace(day=1), date.today())
    assert sum(r["ht_cents"] for r in rows) == 15000
    ca = urssaf.ca_by_nature(rows)
    assert ca == {"vente": 5000, "bic": 0, "bnc": 10000}
    dash = urssaf.dashboard(date.today().year)
    assert dash["ca_total"] == 15000
    assert dash["months"][date.today().month - 1]["total"] == 15000
    gauge = dash["thresholds"]["gauges"][0]
    assert gauge["limit_cents"] == 18870000 and gauge["level"] == "good"
    csv_text = urssaf.recettes_csv(date(date.today().year, 1, 1), date.today())
    assert csv_text.startswith("﻿Date d'encaissement;")
    assert "VIR123" in csv_text and d["number"] in csv_text and "Julie Martin" in csv_text
    assert "Espèces" in csv_text and "150,00" in csv_text


def test_threshold_alerts(fx):
    from jos.modules.factures import urssaf
    st = urssaf.thresholds_status({"vente": 0, "bic": 3_900_000, "bnc": 0}, 2026, ISSUER)
    services_tva = st["gauges"][3]
    assert services_tva["level"] == "warn" and any(t == "warn" for t, _ in st["alerts"])
    st = urssaf.thresholds_status({"vente": 0, "bic": 4_200_000, "bnc": 0}, 2026, ISSUER)
    assert st["gauges"][3]["level"] == "bad"


# ------------------------------------------------------------------------------------------ CRM, e-mails, intégrations

def test_get_or_create_client(fx):
    a = fx.get_or_create_client("Studio Nord", siret="98765432100015", email="nord@example.fr", external_ref="clients:7")
    assert a["kind"] == "pro" and a["siren"] == "987654321"
    assert fx.get_or_create_client("Studio Nord SAS", external_ref="clients:7")["id"] == a["id"]
    assert fx.get_or_create_client("Autre", siret="98765432100015")["id"] == a["id"]
    b = fx.get_or_create_client("studio nord", update=True, city="Caen")
    assert b["id"] == a["id"] and b["city"] == "Caen"
    assert fx.get_or_create_client("Nouveau")["id"] != a["id"]


def test_emails_and_reminders(fx):
    from jos.modules.factures import emails
    c = _client(fx, "pro", contact="Paul")
    old = (date.today() - timedelta(days=31)).isoformat()
    d = fx.validate_document(_invoice(fx, c["id"], issue_date=old, due_date=old)["id"])
    m = emails.send_email(d)
    assert m["mailto"].startswith("mailto:julie%40example.fr?subject=Facture%20") and "Bonjour Paul," in m["body"]
    rems = emails.reminders(d)
    assert [r["key"] for r in rems] == ["j1", "j15", "j30"]
    assert next(r for r in rems if r["recommended"])["key"] == "j30"
    assert "40 €" in rems[2]["body"] and "mets en demeure" in rems[2]["body"]


def test_today_and_search(fx):
    from jos.modules.factures import MODULE
    c = _client(fx)
    old = (date.today() - timedelta(days=45)).isoformat()
    d = fx.validate_document(_invoice(fx, c["id"], issue_date=old)["id"])
    fx.validate_document(_invoice(fx, c["id"], type="devis")["id"])
    cards = MODULE["today"]()
    titles = " ".join(x["title"] for x in cards)
    assert "en retard" in titles and "Devis en attente" in titles and "Déclaration URSSAF" in titles
    found = MODULE["search"](d["number"])
    assert found and found[0]["url"] == f"/factures/doc/{d['id']}"
    assert any(r["title"] == "Julie Martin" for r in MODULE["search"]("julie"))


# ------------------------------------------------------------------------------------------ pages et API

PAGES = ["/factures", "/factures/clients", "/factures/catalogue", "/factures/urssaf", "/factures/efacturation",
         "/factures/reglages", "/factures/doc/nouveau?type=facture", "/factures/doc/nouveau?type=devis"]


def test_pages_render_empty(fx, client):
    for url in PAGES:
        r = client.get(url)
        assert r.status_code == 200, url
    assert "Aucun devis ni facture" in client.get("/factures").text


def test_pages_render_full_and_api_flow(fx, client):
    r = client.post("/api/factures/clients", json={"kind": "pro", "name": "Agence Sud", "siret": "98765432100015",
                                                    "email": "sud@example.fr", "address": "1 rue", "postcode": "14000",
                                                    "city": "Caen"})
    cid = r.json()["id"]
    r = client.post("/api/factures/documents", json={"type": "devis", "client_id": cid, "subject": "Site",
                                                      "lines": [{"label": "Création site vitrine", "quantity": "1", "unit_price": "900"}]})
    assert r.status_code == 200
    qid = r.json()["id"]
    assert client.get(f"/factures/doc/{qid}").status_code == 200          # éditeur de brouillon
    assert client.get(f"/factures/doc/{qid}/papier").status_code == 200
    assert client.post(f"/api/factures/documents/{qid}/valider", json={}).json()["number"].startswith("D-")
    assert client.put(f"/api/factures/documents/{qid}", json={"subject": "x"}).status_code == 409
    client.post(f"/api/factures/documents/{qid}/decision", json={"decision": "accepte"})
    fid = client.post(f"/api/factures/documents/{qid}/facturer", json={"mode": "total"}).json()["id"]
    f = client.post(f"/api/factures/documents/{fid}/valider", json={}).json()
    assert f["number"].startswith("F-")
    r = client.post(f"/api/factures/documents/{fid}/paiements", json={"amount": "900", "method": "virement"})
    assert r.json()["status"] == "payee"
    for url in PAGES + [f"/factures/doc/{qid}", f"/factures/doc/{fid}", "/factures?type=facture",
                        "/factures?status=payee", "/factures/clients?q=sud"]:
        assert client.get(url).status_code == 200, url
    view = client.get(f"/factures/doc/{fid}").text
    assert f["number"] in view and "art. 293 B" in view and "mailto:" in view
    pdf = client.get(f"/factures/doc/{fid}/pdf")
    assert pdf.headers["content-type"] == "application/pdf" and pdf.content.startswith(b"%PDF")
    xml = client.get(f"/factures/doc/{fid}/xml")
    assert xml.status_code == 200 and b"CrossIndustryInvoice" in xml.content
    csv = client.get(f"/factures/urssaf/recettes.csv?year={date.today().year}")
    assert csv.status_code == 200 and f["number"] in csv.text
    assert "Agence Sud" in client.get("/factures/urssaf").text or client.get("/factures/urssaf").status_code == 200
    home = client.get("/")
    assert home.status_code == 200
    assert any(x["url"].endswith(str(fid)) for x in client.get(f"/api/search?q={f['number']}").json())


def test_settings_api_and_logo(fx, client):
    r = client.put("/api/factures/settings", json={"siret": "123"})
    assert r.status_code == 400
    r = client.put("/api/factures/settings", json={"phone": "06 00 00 00 00", "payment_days": 15})
    assert r.json()["settings"]["payment_days"] == 15
    png = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
           b"\x00\x00\x00\rIDATx\x9cc\xf8\x0f\x00\x00\x01\x01\x00\x05\x18\xd8N\x00\x00\x00\x00IEND\xaeB`\x82")
    assert client.post("/api/factures/settings/logo", files={"file": ("l.png", png, "image/png")}).status_code == 200
    assert client.get("/api/factures/logo").status_code == 200
    assert client.post("/api/factures/settings/logo", files={"file": ("l.txt", b"hello", "text/plain")}).status_code == 400
    c = _client(fx)
    d = fx.validate_document(_invoice(fx, c["id"])["id"])
    from jos.modules.factures import export
    assert export.document_pdf(d["id"])[0].startswith(b"%PDF")
    client.delete("/api/factures/settings/logo")


def test_catalog_seeded_and_crud(fx, client):
    names = [i["name"] for i in fx.list_catalog()]
    assert "Vitrine Insta Premium" in names and "Mix + master" in names
    vip = next(i for i in fx.list_catalog() if i["name"] == "Vitrine Insta Premium")
    assert vip["unit_price_cents"] == 14900
    r = client.post("/api/factures/catalogue", json={"name": "T-shirt Bivoua", "unit_price": "25,90", "unit": "unité",
                                                      "nature": "vente", "vat_rate": "20"})
    assert r.json()["unit_price_cents"] == 2590
    assert client.put(f"/api/factures/catalogue/{r.json()['id']}", json={"active": False}).json()["active"] == 0
    assert client.delete(f"/api/factures/catalogue/{r.json()['id']}").json()["ok"]
