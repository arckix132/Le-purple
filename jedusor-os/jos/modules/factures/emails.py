"""Textes d'e-mail : envoi d'un document et relances d'impayés (J+1, J+15, mise en demeure J+30).

Rien n'est envoyé par l'app : on prépare un lien mailto: (le PDF est à joindre à la main) et un texte à copier.
"""
from __future__ import annotations

from datetime import date
from typing import Any
from urllib.parse import quote

from .mentions import date_long, fmt_iban, legal_name
from .money import fmt_eur

REMINDER_STEPS = [
    (1, "j1", "Rappel courtois (J+1)"),
    (15, "j15", "Relance ferme (J+15)"),
    (30, "j30", "Mise en demeure (J+30)"),
]


def _greeting(client: dict[str, Any]) -> str:
    if client.get("kind") == "pro":
        return f"Bonjour {client['contact']}," if client.get("contact") else "Bonjour,"
    name = client.get("contact") or client.get("name") or ""
    return f"Bonjour {name}," if name else "Bonjour,"


def _signature(issuer: dict[str, Any]) -> str:
    lines = [issuer.get("name") or "", issuer.get("trade_name") or "", issuer.get("phone") or "",
             issuer.get("email") or ""]
    return "\n".join(ln for ln in lines if ln)


def _bank(issuer: dict[str, Any]) -> str:
    if not issuer.get("iban"):
        return ""
    bic = f" — BIC {issuer['bic']}" if issuer.get("bic") else ""
    return f"IBAN {fmt_iban(issuer['iban'])}{bic}"


def mailto(to: str, subject: str, body: str) -> str:
    return f"mailto:{quote(to or '')}?subject={quote(subject)}&body={quote(body)}"


def send_email(doc: dict[str, Any]) -> dict[str, str]:
    issuer, client = doc["issuer"], doc.get("client") or {}
    sender = issuer.get("trade_name") or issuer.get("name") or ""
    number = doc.get("number") or "(brouillon)"
    amount = fmt_eur(doc["total_ttc_cents"]).replace(" ", " ")
    about = f" ({doc['subject']})" if doc.get("subject") else ""
    t = doc["type"]
    if t == "devis":
        subject = f"Devis {number} — {sender}"
        body = [_greeting(client), "",
                f"Comme convenu, voici le devis {number}{about}, d'un montant de {amount}.",
                f"Il est valable jusqu'au {date_long(doc.get('valid_until'))}." if doc.get("valid_until") else "",
                "Pour l'accepter, il suffit de me le retourner signé avec la mention « Bon pour accord », "
                "ou de me répondre par e-mail.",
                "", "Je reste disponible pour toute question.", "", "Bonne journée,", _signature(issuer)]
    elif t == "avoir":
        subject = f"Avoir {number} — {sender}"
        src = f" sur la facture {doc['source_number']}" if doc.get("source_number") else ""
        body = [_greeting(client), "", f"Vous trouverez ci-joint l'avoir {number}{src}, d'un montant de {amount}.",
                "", "Bonne journée,", _signature(issuer)]
    else:
        title = "facture d'acompte" if doc.get("kind") == "acompte" else "facture"
        subject = f"Facture {number} — {sender}"
        bank = _bank(issuer)
        body = [_greeting(client), "",
                f"Vous trouverez ci-joint la {title} {number}{about}, d'un montant de {amount}.",
                f"Échéance : {date_long(doc.get('due_date'))}." if doc.get("due_date") else "",
                f"Règlement par virement : {bank} (référence : {number})." if bank else "",
                "", "Merci pour votre confiance.", "", "Bonne journée,", _signature(issuer)]
    text = "\n".join(_compact(body))
    to = client.get("email") or ""
    return {"to": to, "subject": subject, "body": text, "mailto": mailto(to, subject, text)}


def _compact(lines: list[str]) -> list[str]:
    """Supprime les lignes conditionnelles vides sans casser les paragraphes."""
    out: list[str] = []
    for ln in lines:
        if ln == "" and (not out or out[-1] == ""):
            continue
        if ln is None:
            continue
        out.append(ln)
    return [ln for ln in out if ln is not None]


def reminders(doc: dict[str, Any], ref: date | None = None) -> list[dict[str, Any]]:
    """Modèles de relance d'une facture impayée, du plus courtois au plus formel."""
    if doc["type"] != "facture" or not doc.get("number"):
        return []
    ref = ref or date.today()
    issuer, client = doc["issuer"], doc.get("client") or {}
    is_pro = client.get("kind") == "pro"
    number = doc["number"]
    remaining = fmt_eur(doc.get("remaining_cents", doc["total_ttc_cents"])).replace(" ", " ")
    due = date_long(doc.get("due_date"))
    issued = date_long(doc.get("issue_date"))
    days = (ref - date.fromisoformat(doc["due_date"])).days if doc.get("due_date") else 0
    bank = _bank(issuer)
    pay_line = f"Règlement par virement : {bank} (référence : {number})." if bank else ""
    sig = _signature(issuer)
    greet = _greeting(client)
    templates = {
        "j1": (f"Rappel — facture {number}", [
            greet, "",
            f"Sauf erreur de ma part, la facture {number} du {issued}, d'un montant de {remaining}, "
            f"arrivait à échéance le {due} et n'a pas encore été réglée.",
            "Il s'agit sans doute d'un simple oubli : je vous remercie de bien vouloir procéder au règlement.",
            pay_line, "", "Si le paiement a été effectué entre-temps, merci de ne pas tenir compte de ce message.",
            "", "Bonne journée,", sig]),
        "j15": (f"Relance — facture {number} impayée", [
            greet, "",
            f"Malgré mon précédent message, la facture {number} du {issued} ({remaining}), échue le {due}, "
            "reste impayée à ce jour.",
            "Je vous remercie de procéder au règlement sous 8 jours, ou de me contacter si une difficulté se présente.",
            pay_line,
            ("Je vous rappelle que tout retard de paiement entraîne l'application de pénalités de retard et d'une "
             "indemnité forfaitaire pour frais de recouvrement de 40 €, conformément aux conditions de la facture.")
            if is_pro else "",
            "", "Cordialement,", sig]),
        "j30": (f"Mise en demeure de payer — facture {number}", [
            greet, "",
            f"Par la présente, je vous mets en demeure de régler la somme de {remaining}, correspondant à la "
            f"facture {number} émise le {issued} et échue depuis le {due}.",
            "Sans règlement de votre part dans un délai de 8 jours à compter de la réception de ce courrier, "
            "je me réserverai le droit d'engager une procédure de recouvrement (injonction de payer).",
            ("Conformément aux articles L441-10 et D441-5 du Code de commerce, des pénalités de retard sont exigibles "
             "ainsi qu'une indemnité forfaitaire pour frais de recouvrement de 40 €.") if is_pro else
            "Des intérêts de retard au taux légal pourront être réclamés.",
            pay_line, "", "Veuillez agréer mes salutations distinguées,", "", legal_name(issuer), sig]),
    }
    out = []
    recommended = None
    for threshold, key, label in REMINDER_STEPS:
        if days >= threshold:
            recommended = key
    for threshold, key, label in REMINDER_STEPS:
        subject, lines = templates[key]
        body = "\n".join(_compact(lines))
        out.append({"key": key, "label": label, "after_days": threshold, "subject": subject, "body": body,
                    "mailto": mailto(client.get("email") or "", subject, body), "recommended": key == recommended,
                    "formal": key == "j30",
                    "note": "À envoyer de préférence en lettre recommandée avec accusé de réception (en plus de l'e-mail)."
                    if key == "j30" else ""})
    return out
