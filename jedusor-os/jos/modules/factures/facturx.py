"""Factur-X : XML CII (UN/CEFACT Cross Industry Invoice) profil BASIC, embarqué dans un PDF/A-3.

- `build_xml(doc)` produit le XML à partir d'un document validé (facture 380, facture d'acompte 386, avoir 381) ;
- `check_xml(xml)` le valide contre le XSD officiel livré avec la bibliothèque `factur-x` ;
- `embed(pdf, xml)` produit le PDF Factur-X (pièce jointe factur-x.xml + métadonnées XMP PDF/A-3).

Si la bibliothèque `factur-x` n'est pas installée, le XML reste exportable seul (bien formé, via lxml ou
ElementTree) et le PDF est livré sans XML embarqué.
"""
from __future__ import annotations

import logging
import re
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

from .money import cents_to_dec, dec, round_int

log = logging.getLogger("jos.factures")

NS = {
    "rsm": "urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100",
    "ram": "urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100",
    "qdt": "urn:un:unece:uncefact:data:standard:QualifiedDataType:100",
    "udt": "urn:un:unece:uncefact:data:standard:UnqualifiedDataType:100",
}
for _p, _u in NS.items():
    ET.register_namespace(_p, _u)

PROFILE = "basic"
GUIDELINE = "urn:cen.eu:en16931:2017#compliant#urn:factur-x.eu:1p0:basic"
UNIT_CODES = {"heure": "HUR", "h": "HUR", "jour": "DAY", "j": "DAY", "mois": "MON", "forfait": "LS", "lot": "LS",
              "unité": "C62", "titre": "C62", "": "C62"}
TYPE_CODES = {"facture": "380", "acompte": "386", "avoir": "381"}
FRANCHISE_REASON = "TVA non applicable, art. 293 B du CGI"


def available() -> bool:
    try:
        import facturx  # noqa: F401
        return True
    except Exception:
        return False


def _q(tag: str) -> str:
    prefix, local = tag.split(":")
    return f"{{{NS[prefix]}}}{local}"


def _sub(parent: ET.Element, tag: str, text: Any = None, **attrs: str) -> ET.Element:
    el = ET.SubElement(parent, _q(tag), {k: v for k, v in attrs.items() if v is not None})
    if text is not None:
        el.text = str(text)
    return el


def _amount(cents: int) -> str:
    return f"{cents_to_dec(cents):.2f}"


def _qty(value: Any) -> str:
    d = dec(value).normalize()
    return f"{d:f}"


def _date102(parent: ET.Element, tag: str, iso: str) -> None:
    wrapper = _sub(parent, tag)
    _sub(wrapper, "udt:DateTimeString", date.fromisoformat(iso[:10]).strftime("%Y%m%d"), format="102")


def _country(text: str) -> str:
    t = (text or "").strip().lower()
    if t in ("", "france", "fr"):
        return "FR"
    if len(t) == 2:
        return t.upper()
    known = {"belgique": "BE", "suisse": "CH", "luxembourg": "LU", "allemagne": "DE", "espagne": "ES",
             "italie": "IT", "canada": "CA", "royaume-uni": "GB", "monaco": "MC", "pays-bas": "NL"}
    return known.get(t, "FR")


def _address(parent: ET.Element, party: dict[str, Any]) -> None:
    addr = _sub(parent, "ram:PostalTradeAddress")
    if party.get("postcode"):
        _sub(addr, "ram:PostcodeCode", party["postcode"])
    lines = [ln.strip() for ln in (party.get("address") or "").splitlines() if ln.strip()]
    for tag, value in zip(("ram:LineOne", "ram:LineTwo", "ram:LineThree"), lines):
        _sub(addr, tag, value)
    if party.get("city"):
        _sub(addr, "ram:CityName", party["city"])
    _sub(addr, "ram:CountryID", _country(party.get("country") or "France"))


def _vat_category(regime: str, rate: str) -> str:
    if regime == "franchise":
        return "E"
    return "S" if dec(rate) > 0 else "Z"


def build_xml(doc: dict[str, Any]) -> bytes:
    """XML CII Factur-X BASIC d'une facture ou d'un avoir validé."""
    if doc["type"] not in ("facture", "avoir"):
        raise ValueError("Factur-X : seuls les factures et avoirs sont concernés")
    issuer, client = doc["issuer"], doc.get("client") or {}
    regime = doc["vat_regime"]
    number = doc.get("number") or f"BROUILLON-{doc['id']}"
    issue = doc.get("issue_date") or date.today().isoformat()
    type_code = TYPE_CODES["avoir"] if doc["type"] == "avoir" else (
        TYPE_CODES["acompte"] if doc.get("kind") == "acompte" else TYPE_CODES["facture"])

    root = ET.Element(_q("rsm:CrossIndustryInvoice"))
    ctx = _sub(root, "rsm:ExchangedDocumentContext")
    _sub(_sub(ctx, "ram:GuidelineSpecifiedDocumentContextParameter"), "ram:ID", GUIDELINE)

    hdr = _sub(root, "rsm:ExchangedDocument")
    _sub(hdr, "ram:ID", number)
    _sub(hdr, "ram:TypeCode", type_code)
    _date102(hdr, "ram:IssueDateTime", issue)
    notes = []
    if regime == "franchise":
        notes.append((FRANCHISE_REASON, "REG"))
    if doc["type"] == "facture" and client.get("kind") == "pro":
        notes.append((issuer.get("penalties_text") or "", "PMD"))
        notes.append((issuer.get("recovery_text") or "", "PMT"))
    if doc["type"] == "facture" and issuer.get("discount_text"):
        notes.append((issuer["discount_text"], "AAB"))
    for content, code in notes:
        if content:
            note = _sub(hdr, "ram:IncludedNote")
            _sub(note, "ram:Content", content)
            _sub(note, "ram:SubjectCode", code)

    tx = _sub(root, "rsm:SupplyChainTradeTransaction")

    # ---- lignes
    for i, ln in enumerate(doc["lines"], start=1):
        item = _sub(tx, "ram:IncludedSupplyChainTradeLineItem")
        _sub(_sub(item, "ram:AssociatedDocumentLineDocument"), "ram:LineID", str(i))
        prod = _sub(item, "ram:SpecifiedTradeProduct")
        _sub(prod, "ram:Name", ln["label"][:250])
        pu = int(ln["unit_price_cents"])
        qty = dec(ln["quantity"])
        if pu < 0:  # déduction (acompte) : prix positif, quantité négative (BR-27)
            pu, qty = -pu, -qty
        agreement = _sub(item, "ram:SpecifiedLineTradeAgreement")
        _sub(_sub(agreement, "ram:NetPriceProductTradePrice"), "ram:ChargeAmount", _amount(pu))
        delivery = _sub(item, "ram:SpecifiedLineTradeDelivery")
        _sub(delivery, "ram:BilledQuantity", _qty(qty), unitCode=UNIT_CODES.get((ln.get("unit") or "").lower(), "C62"))
        settle = _sub(item, "ram:SpecifiedLineTradeSettlement")
        tax = _sub(settle, "ram:ApplicableTradeTax")
        _sub(tax, "ram:TypeCode", "VAT")
        _sub(tax, "ram:CategoryCode", _vat_category(regime, ln["vat_rate"]))
        _sub(tax, "ram:RateApplicablePercent", f"{dec(ln['vat_rate']):.2f}" if regime != "franchise" else "0")
        gross = round_int(qty * Decimal(pu))
        allowance = gross - int(ln["total_ht_cents"]) if ln["unit_price_cents"] >= 0 else 0
        if allowance:
            ac = _sub(settle, "ram:SpecifiedTradeAllowanceCharge")
            _sub(_sub(ac, "ram:ChargeIndicator"), "udt:Indicator", "false")
            _sub(ac, "ram:ActualAmount", _amount(allowance))
            _sub(ac, "ram:Reason", f"Remise {ln['discount_pct']} %")
        _sub(_sub(settle, "ram:SpecifiedTradeSettlementLineMonetarySummation"), "ram:LineTotalAmount",
             _amount(ln["total_ht_cents"]))

    # ---- parties
    agreement = _sub(tx, "ram:ApplicableHeaderTradeAgreement")
    seller = _sub(agreement, "ram:SellerTradeParty")
    seller_name = (issuer.get("name") or "").strip()
    _sub(seller, "ram:Name", seller_name if seller_name.upper().endswith(" EI") else f"{seller_name} EI")
    siret = re.sub(r"\D", "", issuer.get("siret") or "")
    if siret:
        org = _sub(seller, "ram:SpecifiedLegalOrganization")
        _sub(org, "ram:ID", siret[:9], schemeID="0002")
        if issuer.get("trade_name"):
            _sub(org, "ram:TradingBusinessName", issuer["trade_name"])
    _address(seller, issuer)
    if issuer.get("email"):
        _sub(_sub(seller, "ram:URIUniversalCommunication"), "ram:URIID", issuer["email"], schemeID="EM")
    if regime == "assujetti" and issuer.get("vat_number"):
        _sub(_sub(seller, "ram:SpecifiedTaxRegistration"), "ram:ID", issuer["vat_number"], schemeID="VA")

    buyer = _sub(agreement, "ram:BuyerTradeParty")
    _sub(buyer, "ram:Name", client.get("name") or "Client")
    if client.get("siren"):
        _sub(_sub(buyer, "ram:SpecifiedLegalOrganization"), "ram:ID", client["siren"], schemeID="0002")
    _address(buyer, client)
    if client.get("email"):
        _sub(_sub(buyer, "ram:URIUniversalCommunication"), "ram:URIID", client["email"], schemeID="EM")
    if client.get("vat_number"):
        _sub(_sub(buyer, "ram:SpecifiedTaxRegistration"), "ram:ID", client["vat_number"], schemeID="VA")

    # ---- livraison
    delivery = _sub(tx, "ram:ApplicableHeaderTradeDelivery")
    if doc.get("delivery_address"):
        ship = _sub(delivery, "ram:ShipToTradeParty")
        _sub(ship, "ram:Name", client.get("name") or "Client")
        lines = [ln.strip() for ln in doc["delivery_address"].splitlines() if ln.strip()]
        addr = _sub(ship, "ram:PostalTradeAddress")
        m = re.search(r"\b(\d{5})\s+(.+)$", lines[-1]) if lines else None
        if m:
            _sub(addr, "ram:PostcodeCode", m.group(1))
        street = lines[:-1] if m else lines
        for tag, value in zip(("ram:LineOne", "ram:LineTwo", "ram:LineThree"), street):
            _sub(addr, tag, value)
        if m:
            _sub(addr, "ram:CityName", m.group(2))
        _sub(addr, "ram:CountryID", "FR")
    if doc.get("service_date"):
        event = _sub(delivery, "ram:ActualDeliverySupplyChainEvent")
        _date102(event, "ram:OccurrenceDateTime", doc["service_date"])

    # ---- règlement
    settlement = _sub(tx, "ram:ApplicableHeaderTradeSettlement")
    if doc["type"] == "facture" and doc.get("number"):
        _sub(settlement, "ram:PaymentReference", doc["number"])
    _sub(settlement, "ram:InvoiceCurrencyCode", "EUR")
    if doc["type"] == "facture" and issuer.get("iban"):
        means = _sub(settlement, "ram:SpecifiedTradeSettlementPaymentMeans")
        _sub(means, "ram:TypeCode", "58")  # virement SEPA
        _sub(_sub(means, "ram:PayeePartyCreditorFinancialAccount"), "ram:IBANID", issuer["iban"].replace(" ", ""))
    totals = doc["totals"]
    for v in totals["vat"]:
        tax = _sub(settlement, "ram:ApplicableTradeTax")
        _sub(tax, "ram:CalculatedAmount", _amount(v["amount_cents"]))
        _sub(tax, "ram:TypeCode", "VAT")
        if regime == "franchise":
            _sub(tax, "ram:ExemptionReason", FRANCHISE_REASON)
        _sub(tax, "ram:BasisAmount", _amount(v["base_cents"]))
        _sub(tax, "ram:CategoryCode", _vat_category(regime, v["rate"]))
        if regime == "franchise":
            _sub(tax, "ram:ExemptionReasonCode", "VATEX-FR-FRANCHISE")
        _sub(tax, "ram:RateApplicablePercent", f"{dec(v['rate']):.2f}" if regime != "franchise" else "0")
    if doc.get("service_date") and doc.get("service_end"):
        period = _sub(settlement, "ram:BillingSpecifiedPeriod")
        _date102(period, "ram:StartDateTime", doc["service_date"])
        _date102(period, "ram:EndDateTime", doc["service_end"])
    if doc["type"] == "facture":
        terms = _sub(settlement, "ram:SpecifiedTradePaymentTerms")
        if doc.get("due_date"):
            _sub(terms, "ram:Description", f"Paiement au plus tard le {date.fromisoformat(doc['due_date']).strftime('%d/%m/%Y')}")
            _date102(terms, "ram:DueDateDateTime", doc["due_date"])
    summ = _sub(settlement, "ram:SpecifiedTradeSettlementHeaderMonetarySummation")
    _sub(summ, "ram:LineTotalAmount", _amount(totals["ht_cents"]))
    _sub(summ, "ram:TaxBasisTotalAmount", _amount(totals["ht_cents"]))
    _sub(summ, "ram:TaxTotalAmount", _amount(totals["tva_cents"]), currencyID="EUR")
    _sub(summ, "ram:GrandTotalAmount", _amount(totals["ttc_cents"]))
    _sub(summ, "ram:DuePayableAmount", _amount(totals["ttc_cents"]))
    if doc["type"] == "avoir" and doc.get("source_number"):
        ref = _sub(settlement, "ram:InvoiceReferencedDocument")
        _sub(ref, "ram:IssuerAssignedID", doc["source_number"])
        if doc.get("source_issue_date"):
            wrapper = _sub(ref, "ram:FormattedIssueDateTime")  # attend un qdt:DateTimeString
            _sub(wrapper, "qdt:DateTimeString", date.fromisoformat(doc["source_issue_date"]).strftime("%Y%m%d"),
                 format="102")

    ET.indent(root)
    return b'<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="utf-8")


def check_xml(xml: bytes) -> tuple[bool, str]:
    """Validation XSD (profil BASIC). Renvoie (ok, message)."""
    try:
        ET.fromstring(xml)
    except ET.ParseError as exc:
        return False, f"XML mal formé : {exc}"
    if not available():
        return True, "XML bien formé (validation XSD indisponible : bibliothèque factur-x absente)"
    from facturx import xml_check_xsd
    try:
        xml_check_xsd(xml, flavor="factur-x", level=PROFILE)
        return True, "XML conforme au schéma Factur-X BASIC"
    except Exception as exc:  # la lib lève une Exception générique avec le détail du XSD
        return False, str(exc)


_ICC_CANDIDATES = [
    "/System/Library/ColorSync/Profiles/sRGB Profile.icc",
    "/usr/share/color/icc/colord/sRGB.icc",
    "/usr/share/color/icc/sRGB.icc",
    "/usr/share/color/icc/ghostscript/srgb.icc",
]


def _add_output_intent(pdf: bytes) -> bytes:
    """Ajoute un OutputIntent sRGB (exigé par PDF/A) si un profil ICC est disponible sur la machine."""
    icc = next((Path(p) for p in _ICC_CANDIDATES if Path(p).is_file()), None)
    if not icc:
        return pdf
    try:
        import io

        from pypdf import PdfReader, PdfWriter
        from pypdf.generic import ArrayObject, DecodedStreamObject, DictionaryObject, NameObject, NumberObject, \
            TextStringObject
        writer = PdfWriter(clone_from=PdfReader(io.BytesIO(pdf)))
        stream = DecodedStreamObject()
        stream.set_data(icc.read_bytes())
        stream.update({NameObject("/N"): NumberObject(3)})
        intent = DictionaryObject({
            NameObject("/Type"): NameObject("/OutputIntent"),
            NameObject("/S"): NameObject("/GTS_PDFA1"),
            NameObject("/OutputConditionIdentifier"): TextStringObject("sRGB IEC61966-2.1"),
            NameObject("/Info"): TextStringObject("sRGB IEC61966-2.1"),
            NameObject("/DestOutputProfile"): writer._add_object(stream),
        })
        writer._root_object[NameObject("/OutputIntents")] = ArrayObject([writer._add_object(intent)])
        out = io.BytesIO()
        writer.write(out)
        return out.getvalue()
    except Exception:
        log.exception("OutputIntent sRGB non ajouté")
        return pdf


def embed(pdf: bytes, xml: bytes, doc: dict[str, Any]) -> bytes:
    """PDF + XML -> PDF Factur-X (PDF/A-3 avec factur-x.xml embarqué). Sans la lib : PDF inchangé."""
    if not available():
        return pdf
    from facturx import generate_from_binary
    meta = {
        "author": doc["issuer"].get("name") or "Jédusor OS",
        "keywords": "Factur-X, Facture",
        "title": f"{doc.get('type_label', 'Facture')} {doc.get('number') or ''}".strip(),
        "subject": f"{doc.get('type_label', 'Facture')} {doc.get('number') or ''} du {doc.get('issue_date') or ''}",
    }
    return generate_from_binary(_add_output_intent(pdf), xml, flavor="factur-x", level=PROFILE, check_xsd=True,
                                pdf_metadata=meta, lang="fr-FR")

