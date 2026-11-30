from datetime import date, datetime, timedelta

import pytest

from jos.modules.clients import audit, seed, service
from jos.modules.clients import templates_msgs as msgs


@pytest.fixture
def cid(client):
    return service.create_contact({"name": "Test Prospect", "handle": "test.prospect", "niche": "Danse",
                                   "strength": "ton Reel à 10K vues", "problem": "ta bio est vide"})


def ago(days):
    return (datetime.now() - timedelta(days=days)).replace(microsecond=0).isoformat()


# ---------------------------------------------------------------- Pipeline et historique

def test_create_defaults(cid):
    c = service.get_contact(cid)
    assert c["handle"] == "@test.prospect"
    assert c["stage"] == "repere" and c["value"] == 149
    assert c["events"][0]["kind"] == "creation"


def test_transitions_and_history(cid):
    service.move(cid, "contacte")
    service.move(cid, "proposition")
    c = service.move(cid, "gagne")
    assert c["won_at"] and c["max_stage"] == service.STAGE_KEYS.index("gagne")
    assert c["next_action"].startswith("Livrer") and c["deadline"]
    labels = [e["label"] for e in c["events"] if e["kind"] == "etape"]
    assert "Proposition envoyée → Gagné" in labels and "Repéré → Contacté" in labels
    c = service.move(cid, "livre")
    assert c["delivered_at"] and c["next_action"].startswith("Suivi J+7")
    c = service.move(cid, "discussion")  # retour en arrière : la vente n'est plus acquise
    assert c["won_at"] is None and c["beta"] == 0 and c["max_stage"] == service.STAGE_KEYS.index("livre")
    with pytest.raises(ValueError):
        service.move(cid, "nimporte")


def test_events_side_effects(cid):
    r = service.add_event(cid, "dm", at=ago(5))
    assert r["moved_to"] == "contacte"
    r = service.add_event(cid, "reponse")
    assert r["moved_to"] == "discussion" and r["contact"]["replied_at"]


def test_reorder_lane(client):
    a = service.create_contact({"name": "A"})
    b = service.create_contact({"name": "B"})
    service.move(b, "audit")
    service.move(a, "audit", order=[a, b])
    lane = [c["id"] for c in service.list_contacts(stage="audit") if c["id"] in (a, b)]
    assert lane == [a, b]


# ---------------------------------------------------------------- Relances et jours ouvrés

def test_followup_rule(cid):
    today = date.today()
    service.add_event(cid, "dm", at=ago(2))
    assert service.get_contact(cid, today)["followup"]["type"] == "wait"
    fu = service.get_contact(cid, today + timedelta(days=2))["followup"]
    assert fu["type"] == "relance" and fu["template"] == "relance_1"
    service.add_event(cid, "relance", at=ago(0))
    service.add_event(cid, "relance", at=ago(0))
    with pytest.raises(service.FollowupLimit):
        service.add_event(cid, "relance")
    fu = service.get_contact(cid, today + timedelta(days=4))["followup"]
    assert fu["type"] == "stop"


def test_followup_ignored_after_reply(cid):
    service.add_event(cid, "dm", at=ago(10))
    service.add_event(cid, "reponse", at=ago(9))
    assert service.get_contact(cid)["followup"] is None


def test_business_days():
    mon = date(2026, 11, 30)
    assert service.add_business_days(mon, 5) == date(2026, 12, 7)
    assert service.add_business_days(date(2026, 12, 4), 1) == date(2026, 12, 7)  # vendredi -> lundi
    # 25 décembre férié : gagné le mardi 22 -> mardi 29 (24, 26/27 week-end, 28, 29)
    assert service.add_business_days(date(2026, 12, 22), 5) == date(2026, 12, 30)
    assert service.business_days_between(mon, date(2026, 12, 7)) == 5
    assert service.business_days_between(date(2026, 12, 7), mon) == -5
    assert date(2026, 4, 6) in service.french_holidays(2026)  # lundi de Pâques 2026


def test_delivery_deadline_in_agenda(cid):
    service.move(cid, "gagne", at=ago(1))
    ag = service.agenda()
    assert any(c["id"] == cid for c in ag["deliveries"])


# ---------------------------------------------------------------- Modèles

def test_template_fill():
    text, missing = msgs.fill("Salut {prenom}, {point_fort}. {inconnue}", {"prenom": "Ambrou", "point_fort": ""})
    assert text == "Salut Ambrou, [point fort]. {inconnue}"
    assert missing == ["point_fort"]


def test_templates_render_from_contact(cid):
    c = service.get_contact(cid)
    r = msgs.render("premier_contact_b", c)
    assert "Test" in r["text"] and "@test.prospect" in r["text"] and "ta bio est vide" in r["text"]
    assert not r["missing"]
    assert len(msgs.TEMPLATES) >= 11
    for t in msgs.render_all(c):
        assert "{" not in t["text"], t["key"]


def test_copy_logs_history(client, cid):
    r = client.post(f"/api/clients/contacts/{cid}/copied", json={"template": "premier_contact_a"})
    assert r.status_code == 200 and r.json()["moved_to"] == "contacte"
    labels = [e["label"] for e in service.list_events(cid)]
    assert any(label.startswith("DM copié") for label in labels)
    client.post(f"/api/clients/contacts/{cid}/copied", json={"template": "relance_1"})
    client.post(f"/api/clients/contacts/{cid}/copied", json={"template": "relance_2"})
    assert client.post(f"/api/clients/contacts/{cid}/copied", json={"template": "relance_2"}).status_code == 409


# ---------------------------------------------------------------- Audit et livrable

def test_audit_normalize_and_message(cid):
    a = audit.save_audit(cid, {"scores": {"bio": 14, "photo": "5"}, "good": "Bon contenu\n\n- Niche claire",
                               "priorities": ["Changer la bio"]})
    assert a["scores"]["bio"] == 10 and a["scores"]["photo"] == 5 and a["scores"]["cta"] is None
    assert a["good"] == ["Bon contenu", "Niche claire"]
    assert len(a["plan"]) == 14 and len(a["reels"]) == 10 and len(a["followup"]) == 7
    msg = audit.to_message(service.get_contact(cid), a)
    assert msg.startswith("Salut Test") and "1. Changer la bio" in msg


def test_radar_svg():
    svg = str(audit.radar_svg({"bio": 5, "photo": 10}))
    assert svg.startswith("<svg") and "radar-area" in svg and svg.count("radar-label") == 6
    assert "radar-area" not in str(audit.radar_svg({}))


def test_deliverable_empty(client, cid):
    r = client.get(f"/clients/{cid}/livrable")
    assert r.status_code == 200
    assert "encore vide" in r.text and "Vitrine Insta Premium" in r.text and "Constat" not in r.text


def test_deliverable_full(client, cid):
    audit.save_audit(cid, seed.AMBROU_AUDIT)
    r = client.get(f"/clients/{cid}/livrable")
    assert r.status_code == 200
    for part in ("Constat", "Scores", "Les 3 priorités", "Plan de contenu 14 jours", "Stratégie d'acquisition",
                 "Suivi 7 jours", "<svg", "encore vide"):
        assert (part in r.text) == (part != "encore vide"), part
    assert client.get(f"/clients/{cid}/livrable.txt").text.startswith("Salut Test")
    for b in seed.AMBROU_AUDIT["bios"]:
        assert len(b["text"]) <= audit.BIO_LIMIT


def test_checklist_logs(cid):
    audit.set_checklist(cid, "pdf", True)
    assert audit.get_audit(cid)["checklist"]["pdf"] is True
    assert any(e["kind"] == "livraison" for e in service.list_events(cid))


def test_mini_audit_lines():
    for checks in ({}, {k: True for k, *_ in audit.EXPRESS_CHECKS}, {"bio": True, "cta": True}):
        for pf, pb in (("", ""), ("ton Reel", "ta bio")):
            text = audit.mini_audit_message("Léa", checks, pf, pb, "@lea")
            assert 5 <= len(text.splitlines()) <= 8, text


# ---------------------------------------------------------------- Stats, seed, intégrations

def test_stats_funnel(client):
    before = service.stats()
    a = service.create_contact({"name": "Funnel A", "source": "Test-source"})
    service.add_event(a, "dm")
    service.add_event(a, "reponse")
    service.move(a, "gagne")
    b = service.create_contact({"name": "Funnel B", "source": "Test-source"})
    service.add_event(b, "dm")
    service.move(b, "perdu")
    s = service.stats()
    counts = {f["stage"]: f["count"] for f in s["funnel"]}
    old = {f["stage"]: f["count"] for f in before["funnel"]}
    assert counts["repere"] - old["repere"] == 2
    assert counts["contacte"] - old["contacte"] == 2
    assert counts["gagne"] - old["gagne"] == 1
    assert s["revenue_won"] - before["revenue_won"] == 149
    src = next(x for x in s["sources"] if x["source"] == "Test-source")
    assert src["total"] == 2 and src["won"] == 1 and src["rate"] == 0.5
    assert all(f["rate"] is None or 0 <= f["rate"] <= 1 for f in s["funnel"])


def test_seed_idempotent(client):
    n = len(service.list_contacts(q="ambrouu1"))
    assert n == 1  # semé au démarrage
    assert seed.seed_initial() is False
    assert seed.seed_initial(force=True) is False
    assert len(service.list_contacts(q="ambrouu1")) == 1
    amb = service.list_contacts(q="ambrouu1")[0]
    assert amb["stage"] == "audit" and amb["followers"] == 1122
    assert audit.average(audit.get_audit(amb["id"])) is not None


def test_example_load_and_clear(client):
    assert client.post("/api/clients/example").json()["created"] == len(seed.EXAMPLES)
    assert client.post("/api/clients/example").json()["created"] == 0
    assert seed.has_example()
    assert client.delete("/api/clients/example").json()["deleted"] == len(seed.EXAMPLES)
    assert not seed.has_example()


def test_capture(client):
    from jos.modules.clients import MODULE
    r = MODULE["capture"]["instagram"]({"url": "https://www.instagram.com/capture.test/", "followers": "2300",
                                        "title": "Capture Test (@capture.test) • Instagram"})
    assert r["ok"] and r["url"].startswith("/clients/") and "ajouté" in r["message"]
    c = service.get_contact(int(r["url"].rsplit("/", 1)[1]))
    assert c["handle"] == "@capture.test" and c["stage"] == "repere" and c["followers"] == 2300
    again = MODULE["capture"]["tiktok"]({"handle": "capture.test"})
    assert again["ok"] and again["url"] == r["url"] and "déjà" in again["message"]


def test_today_and_search(client, cid):
    from jos.modules.clients import MODULE
    cards = MODULE["today"]()
    assert cards and cards[-1]["title"] == "Places bêta restantes"
    assert any(x["url"] == f"/clients/{cid}" for x in MODULE["search"]("test.prospect"))


def test_pages_render(client, cid):
    for url in ("/clients", "/clients?vue=liste", "/clients/relances", "/clients/modeles",
                f"/clients/modeles?contact={cid}", "/clients/mini-audit", f"/clients/mini-audit?contact={cid}",
                "/clients/stats", f"/clients/{cid}", f"/clients/{cid}/audit"):
        r = client.get(url)
        assert r.status_code == 200, url
    assert client.get("/clients/999999").status_code == 404


def test_api_crud_and_quote(client):
    r = client.post("/api/clients/contacts", json={"name": "API", "stage": "discussion", "tags": "B, a, b"})
    assert r.status_code == 201
    c = r.json()
    assert c["stage"] == "discussion" and c["tags"] == "b, a"
    assert client.patch(f"/api/clients/contacts/{c['id']}", json={"followers": 42}).json()["followers"] == 42
    assert client.post("/api/clients/contacts", json={"name": ""}).status_code == 400
    q = client.get(f"/clients/{c['id']}/devis", follow_redirects=False)
    loc = q.headers["location"]
    assert q.status_code == 303 and loc.startswith("/factures/")
    assert "Vitrine" in loc and ("client_id=" in loc or loc.startswith("/factures/devis/nouveau?"))
    assert client.get(loc).status_code in (200, 404)
    r = client.post("/api/clients/mini-audit", json={"contact_id": c["id"], "checks": {"bio": True},
                                                     "point_fort": "x", "probleme": "y", "save": True})
    assert 5 <= r.json()["lines"] <= 8
    assert client.delete(f"/api/clients/contacts/{c['id']}").json()["ok"]
