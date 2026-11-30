"""API CRUD, versions, recherche, idées, import/export, intégrations noyau, rendu des pages."""
from datetime import datetime, timedelta

from jos.modules.carnet import constraints, service


def _create(client, **kw):
    body = {"title": "Test", "content": "[Couplet 1]\nJ'ai la thune\nJ'vise la lune", **kw}
    r = client.post("/api/carnet/texts", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def test_crud(client):
    t = _create(client, title="Nuit blanche", bpm=92, tags="nuit, Egotrip, nuit")
    assert t["status"] == "brouillon" and t["bars"] == 2 and t["tags"] == "nuit, egotrip"
    r = client.put(f"/api/carnet/texts/{t['id']}", json={"status": "fini", "bpm": 140})
    assert r.status_code == 200 and r.json()["status"] == "fini" and r.json()["bpm"] == 140
    assert r.json()["content"] == t["content"]  # mise à jour partielle
    assert client.put(f"/api/carnet/texts/{t['id']}", json={"status": "nimporte"}).status_code == 422
    assert client.put(f"/api/carnet/texts/{t['id']}", json={"bpm": 5}).status_code == 422
    assert client.get(f"/api/carnet/texts/{t['id']}").json()["title"] == "Nuit blanche"
    assert client.delete(f"/api/carnet/texts/{t['id']}").status_code == 200
    assert client.get(f"/api/carnet/texts/{t['id']}").status_code == 404
    assert client.get("/api/carnet/texts/999999").status_code == 404


def test_versions_every_five_minutes():
    t0 = datetime(2026, 1, 1, 12, 0, 0)
    t = service.create_text({"title": "Versions", "content": "v1"}, now=t0)
    assert len(service.list_versions(t["id"])) == 1  # création
    r = service.update_text(t["id"], {"content": "v2"}, now=t0 + timedelta(minutes=2))
    assert not r["version_created"]
    r = service.update_text(t["id"], {"content": "v3"}, now=t0 + timedelta(minutes=6))
    assert r["version_created"]
    r = service.update_text(t["id"], {"content": "v4"}, now=t0 + timedelta(minutes=7))
    assert not r["version_created"]
    r = service.update_text(t["id"], {"title": "Autre"}, now=t0 + timedelta(minutes=30))
    assert not r["version_created"]  # pas de changement de contenu
    versions = service.list_versions(t["id"])
    assert [v["reason"] for v in versions] == ["auto", "creation"]


def test_versions_restore_api(client):
    t = _create(client, content="première version")
    client.put(f"/api/carnet/texts/{t['id']}", json={"content": "deuxième version"})
    v = client.post(f"/api/carnet/texts/{t['id']}/versions").json()
    assert v["content"] == "deuxième version" and v["reason"] == "manuel"
    versions = client.get(f"/api/carnet/texts/{t['id']}/versions").json()
    first = [x for x in versions if x["reason"] == "creation"][0]
    assert client.get(f"/api/carnet/versions/{first['id']}").json()["content"] == "première version"
    r = client.post(f"/api/carnet/texts/{t['id']}/versions/{first['id']}/restore")
    assert r.status_code == 200 and r.json()["content"] == "première version"
    reasons = [x["reason"] for x in client.get(f"/api/carnet/texts/{t['id']}/versions").json()]
    assert "avant restauration" in reasons
    other = _create(client)
    assert client.post(f"/api/carnet/texts/{other['id']}/versions/{first['id']}/restore").status_code == 404


def test_list_search_sort_filter(client):
    a = _create(client, title="Zèbre urbain", content="Les néons de la ville\nUn kangourou sur le périph", tags="ville")
    b = _create(client, title="Aube", content="Rien à voir", status="fini")
    found = client.get("/api/carnet/texts", params={"q": "kangourou"}).json()
    assert [t["id"] for t in found] == [a["id"]]
    found = client.get("/api/carnet/texts", params={"q": "neon"}).json()  # sans accent
    assert a["id"] in [t["id"] for t in found]
    assert b["id"] in [t["id"] for t in client.get("/api/carnet/texts", params={"status": "fini"}).json()]
    assert [t["id"] for t in client.get("/api/carnet/texts", params={"tag": "ville"}).json()] == [a["id"]]
    titles = [t["title"] for t in client.get("/api/carnet/texts", params={"sort": "titre"}).json()]
    assert titles == sorted(titles, key=str.lower)
    client.delete(f"/api/carnet/texts/{a['id']}")
    assert client.get("/api/carnet/texts", params={"q": "kangourou"}).json() == []


def test_analyze_and_rhymes_api(client):
    r = client.post("/api/carnet/analyze", json={"text": "[Refrain]\nriche\ntriche", "bpm": 120}).json()
    assert r["bars"] == 2 and r["lines"][1]["rhyme"]["exact"]
    r = client.get("/api/carnet/rhymes", params={"word": "oseille"}).json()
    assert "soleil" in [x["word"] for x in r["groups"]["pauvre"]]
    assert client.get("/api/carnet/syllables", params={"text": "la musique\nthune"}).json() == {"lines": [3, 1]}


def test_ideas(client):
    r = client.post("/api/carnet/ideas", json={"content": "Le bitume a de la mémoire", "kind": "punchline", "tags": "rue"})
    assert r.status_code == 201
    idea = r.json()
    assert client.post("/api/carnet/ideas", json={"content": "  "}).status_code == 422
    assert client.post("/api/carnet/ideas", json={"content": "x", "kind": "poeme"}).status_code == 422
    r = client.put(f"/api/carnet/ideas/{idea['id']}", json={"favorite": True})
    assert r.json()["favorite"] == 1
    favs = client.get("/api/carnet/ideas", params={"favorite": True}).json()
    assert idea["id"] in [i["id"] for i in favs]
    assert client.get("/api/carnet/ideas", params={"q": "bitume"}).json()[0]["id"] == idea["id"]
    assert client.delete(f"/api/carnet/ideas/{idea['id']}").status_code == 200
    assert client.delete(f"/api/carnet/ideas/{idea['id']}").status_code == 404


def test_constraints(client):
    c = client.get("/api/carnet/constraint").json()
    assert c["theme"] and len(c["words"]) == 3 and 60 <= c["bpm"] <= 170
    assert constraints.of_the_day() == constraints.of_the_day()
    assert len(set(constraints.draw(1)["words"])) == 3
    assert client.get("/api/carnet/constraint", params={"random_draw": True}).status_code == 200


def test_import_export(client):
    files = [
        ("files", ("vieux_son.txt", "Ligne une\nLigne deux".encode("utf-8"), "text/plain")),
        ("files", ("brouillon.md", "# Mon titre\n\n## Couplet 1\n**Fort** et clair\n".encode("utf-8"), "text/markdown")),
        ("files", ("image.png", b"\x89PNG", "image/png")),
    ]
    r = client.post("/api/carnet/import", files=files).json()
    assert len(r["created"]) == 2 and len(r["errors"]) == 1
    txt, md = r["created"]
    assert txt["title"] == "vieux son" and txt["content"] == "Ligne une\nLigne deux"
    assert md["title"] == "Mon titre" and md["content"] == "[Couplet 1]\nFort et clair"
    exp = client.get(f"/api/carnet/texts/{md['id']}/export.txt")
    assert exp.status_code == 200 and "attachment" in exp.headers["content-disposition"]
    assert exp.text.startswith("Mon titre\n") and "[Couplet 1]" in exp.text


def test_beats_integration_degrades(client):
    r = client.get("/api/carnet/beats").json()
    assert set(r) == {"available", "items"}
    assert client.get("/api/carnet/beats/999999/audio").status_code == 404


def test_seed_idempotent_and_removable(client):
    from jos import config
    config.save_settings("carnet", {"seeded": False})
    service.remove_seed()
    assert service.seed() is True
    assert service.seed() is False
    seeded = [t for t in service.list_texts() if t["seed"]]
    assert len(seeded) == 1 and seeded[0]["title"] == service.SEED_TITLE
    assert client.delete("/api/carnet/seed").json()["removed"] >= 1
    assert not [t for t in service.list_texts() if t["seed"]]
    assert service.seed() is False  # supprimé une fois : ne revient pas


def test_today_and_search(client):
    t = _create(client, title="Brouillon du jour zorglub", content="Un mot rare : zorglub")
    cards = service.today()
    assert cards[0]["title"].startswith("Contrainte")
    assert any(c.get("url") == f"/carnet/{t['id']}" for c in cards)
    assert any("semaine" in c["title"] for c in cards)
    res = client.get("/api/search", params={"q": "zorglub"}).json()
    assert any(x["url"] == f"/carnet/{t['id']}" and x["module"] == "Carnet" for x in res)
    client.post("/api/carnet/ideas", json={"content": "punchline zorglubienne"})
    assert any(x["url"] == "/carnet/idees" for x in service.search("zorglubienne"))


def test_pages_render(client):
    t = _create(client, title="Page <test>", content="[Couplet 1]\nJ'ai la thune\nJ'vise la lune")
    r = client.get("/carnet")
    assert r.status_code == 200 and "Carnet" in r.text and "Page &lt;test&gt;" in r.text
    assert 'href="/static/carnet/carnet.css"' in r.text
    r = client.get("/carnet/_cards", params={"q": "thune"})
    assert r.status_code == 200 and f"/carnet/{t['id']}" in r.text
    r = client.get("/carnet/_cards", params={"q": "aucunresultatpossible"})
    assert "Aucun texte" in r.text
    r = client.get(f"/carnet/{t['id']}")
    assert r.status_code == 200 and 'id="ed-text"' in r.text and 'id="ed-overlay"' in r.text
    assert "/static/carnet/editor.js" in r.text and "Rimes" in r.text and "Métronome" in r.text
    r = client.get(f"/carnet/{t['id']}/imprimer")
    assert r.status_code == 200 and "Couplet 1" in r.text and "J&#39;ai la thune" in r.text
    r = client.get("/carnet/idees")
    assert r.status_code == 200 and "Contrainte du jour" in r.text
    assert client.get("/carnet/_ideas").status_code == 200
    assert client.get("/carnet/999999").status_code == 404
    for asset in ("carnet.css", "editor.js", "metronome.js", "list.js", "ideas.js"):
        assert client.get(f"/static/carnet/{asset}").status_code == 200
    nav = client.get("/").text
    assert 'href="/carnet"' in nav
