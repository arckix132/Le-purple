"""Tests du module Sorties : planner, splits, PDF, .ics, seed, pages et API."""
from datetime import date, timedelta

import pytest

from jos import db
from jos.modules.sorties import contracts, ics, pdf, planner, seed, service


# ---------- Planner (pur) ----------

def test_plan_dates_relative_to_release():
    release = date(2027, 1, 15)  # vendredi
    tasks = planner.build_tasks(release, planner.preset_tasks())
    by_title = {t["title"]: t for t in tasks}
    assert by_title["Finaliser le master"]["due_date"] == "2026-12-11"           # J-35
    assert by_title["Pochette 3000 × 3000 px"]["offset_days"] == -35
    assert by_title["Envoi au distributeur"]["due_date"] == (release - timedelta(days=28)).isoformat()
    assert by_title["Pitch Spotify for Artists"]["offset_days"] <= -planner.PITCH_MIN
    assert by_title["Bilan à 4 semaines"]["due_date"] == "2027-02-12"           # J+28
    assert any(t["offset_days"] == 0 for t in tasks)
    assert [t["due_date"] for t in tasks] == sorted(t["due_date"] for t in tasks)


def test_friday_warning_and_lead_time():
    today = date(2026, 11, 30)
    assert planner.release_warnings(date(2027, 1, 15), today) == []
    codes = [w["code"] for w in planner.release_warnings(date(2027, 1, 13), today)]  # mercredi
    assert codes == ["not_friday"]
    assert "short_lead" in [w["code"] for w in planner.release_warnings(date(2026, 12, 18), today)]
    assert "no_pitch" in [w["code"] for w in planner.release_warnings(date(2026, 12, 4), today)]
    nf = planner.next_friday(today)
    assert nf.weekday() == 4 and (nf - today).days >= 35


def test_shift_weeks_gantt_progress():
    release = date(2027, 1, 15)
    tasks = planner.build_tasks(release, planner.preset_tasks())
    planner.shift_tasks(tasks, release + timedelta(days=7))
    assert tasks[0]["due_date"] == (release + timedelta(days=7 + tasks[0]["offset_days"])).isoformat()
    weeks = planner.group_by_week(tasks, release + timedelta(days=7))
    assert sum(len(w["tasks"]) for w in weeks) == len(tasks)
    assert any(w["rel"] == "Semaine de sortie" for w in weeks)
    chart = planner.gantt(tasks, release, today=date(2026, 12, 1))
    assert len(chart["rows"]) == len(tasks)
    assert all(0 <= r["left"] <= 100 and r["left"] + r["width"] <= 100.01 for r in chart["rows"])
    tasks[0]["status"] = "fait"
    tasks[1]["status"] = "ignore"
    p = planner.progress(tasks)
    assert p["total"] == len(tasks) - 1 and p["done"] == 1
    assert planner.jlabel(-35) == "J-35" and planner.jlabel(0) == "Jour J" and planner.jlabel(7) == "J+7"


# ---------- Splits ----------

def test_split_validation():
    ok = [{"legal_name": "A", "lyrics_share": 100, "music_share": 50, "master_share": 60},
          {"artist_name": "Nomad", "lyrics_share": 0, "music_share": 50, "master_share": 40}]
    assert service.validate_splits(ok)["ok"]
    bad = [dict(ok[0], music_share=40), ok[1]]
    v = service.validate_splits(bad)
    assert not v["ok"] and not v["columns"]["music_share"]["ok"] and v["columns"]["master_share"]["ok"]
    assert any("Musique" in e for e in v["errors"])
    assert not service.validate_splits([])["ok"]
    assert not service.validate_splits([{"lyrics_share": 100, "music_share": 100, "master_share": 100}])["ok"]
    inst = [{"legal_name": "A", "lyrics_share": 0, "music_share": 100, "master_share": 100}]
    assert service.validate_splits(inst, instrumental=True)["ok"]
    assert not service.validate_splits(inst, instrumental=False)["ok"]
    floats = [{"legal_name": n, "lyrics_share": 33.33, "music_share": 33.33, "master_share": 33.33} for n in "AB"]
    floats.append({"legal_name": "C", "lyrics_share": 33.34, "music_share": 33.34, "master_share": 33.34})
    assert service.validate_splits(floats)["ok"]


def test_formats():
    assert service.normalize_isrc("fr-abc-26-00001") == "FRABC2600001"
    assert service.format_isrc("FRABC2600001") == "FR-ABC-26-00001"
    with pytest.raises(ValueError):
        service.normalize_isrc("FR-123")
    assert service.parse_duration("3:25") == 205 and service.parse_duration("") is None
    with pytest.raises(ValueError):
        service.parse_duration("trois minutes")


# ---------- .ics ----------

def test_ics_rfc5545():
    ev = ics.Event(uid="sorties-task-1@jedusor-os", summary="Pitch; Spotify, \\ test", start=date(2027, 1, 1),
                   description="Ligne 1\nLigne 2 " + "é" * 80)
    body = ics.build_calendar([ev], name="Test")
    assert body.startswith("BEGIN:VCALENDAR\r\n") and body.endswith("END:VCALENDAR\r\n")
    assert "\n" not in body.replace("\r\n", "")
    assert "UID:sorties-task-1@jedusor-os" in body
    assert "SUMMARY:Pitch\\; Spotify\\, \\\\ test" in body
    assert "Ligne 1\\nLigne 2" in body
    assert "DTSTART;VALUE=DATE:20270101" in body and "DTEND;VALUE=DATE:20270102" in body
    assert "VERSION:2.0" in body and "PRODID:" in body and "DTSTAMP:" in body
    for line in body.split("\r\n"):
        assert len(line.encode("utf-8")) <= 75
    unfolded = body.replace("\r\n ", "")
    assert "é" * 80 in unfolded
    assert body.count("BEGIN:VEVENT") == body.count("END:VEVENT") == 1


# ---------- Contrat & PDF ----------

def test_contract_articles_and_pdf():
    lic = {**service.license_defaults("wav", "vente"), "beat_title": "Memories", "licensee_artist": "MC Test"}
    arts = contracts.build_articles(lic)
    text = " ".join(" ".join(a["paragraphs"]) for a in arts)
    assert "200 000 écoutes" in text and "prod. Jédusor" in text and "non exclusive" in text
    assert [a["number"] for a in arts] == list(range(1, len(arts) + 1))
    excl = contracts.build_articles({**service.license_defaults("exclusive"), "beat_title": "X"})
    assert "exclusive" in " ".join(excl[1]["paragraphs"]) and "illimité" not in excl[1]["paragraphs"][0]
    data = pdf.license_pdf(lic)
    assert data.startswith(b"%PDF") and len(data) > 3000


# ---------- Seed ----------

def test_seed_idempotent(client):
    n_tracks = db.row("SELECT COUNT(*) AS n FROM sorties_tracks")["n"]
    n_tpl = db.row("SELECT COUNT(*) AS n FROM sorties_templates")["n"]
    assert n_tracks >= 11 and n_tpl >= 2
    assert seed.seed() is False
    assert seed.seed(force=True) is True  # drapeau ignoré : INSERT OR IGNORE sur seed_key
    assert db.row("SELECT COUNT(*) AS n FROM sorties_tracks")["n"] == n_tracks
    assert db.row("SELECT COUNT(*) AS n FROM sorties_templates")["n"] == n_tpl
    assert db.row("SELECT COUNT(*) AS n FROM sorties_tracks WHERE isrc != '' OR release_date IS NOT NULL "
                  "AND seed_key IS NOT NULL")["n"] == 0
    time = db.row("SELECT * FROM sorties_tracks WHERE seed_key = 'time'")
    assert time["producers"] == "Nomad" and time["title"] == "Time"
    p = db.row("SELECT * FROM sorties_projects WHERE seed_key = 'jeune-star-2'")
    assert service.get_project(p["id"])["tracks"][0]["title"] == "Encore Malcolm X"


# ---------- Pages & API ----------

def test_pages_empty_states(client):
    # Le seed ne crée ni plan ni licence : ces pages affichent leur état vide.
    if not service.list_plans():
        r = client.get("/sorties/plans")
        assert r.status_code == 200 and "Aucun plan de sortie" in r.text
        assert "Aucune sortie planifiée" in client.get("/sorties").text
    if not service.list_licenses():
        assert "Aucun contrat de licence" in client.get("/sorties/licences").text
    from jos import ui
    html = ui.env.get_template("sorties/catalogue.html").render(
        sub="catalogue", tracks=[], total=0, counts={}, q="", statut="", vue="morceaux", projects=[],
        statuses=service.TRACK_STATUSES, kinds=service.PROJECT_KINDS, keys=[], me=service.settings())
    assert "Catalogue vide" in html and "Aucun projet" in html


def test_full_flow(client):
    for url in ["/sorties", "/sorties/catalogue", "/sorties/catalogue?vue=projets&statut=enregistre",
                "/sorties/modeles", "/sorties/epk", "/sorties/epk/imprimer", "/sorties/licences/nouvelle?sens=achat"]:
        r = client.get(url)
        assert r.status_code == 200, url
    assert "Case Départ" in client.get("/sorties/catalogue").text
    assert "JÉDUSOR" in client.get("/sorties/epk/imprimer").text.upper()

    r = client.post("/api/sorties/tracks", json={"title": "Test sortie", "producers": "Nomad", "duration": "3:05",
                                                  "bpm": "", "isrc": "FR-XYZ-26-00042"})
    assert r.status_code == 201, r.text
    tid = r.json()["id"]
    assert r.json()["isrc"] == "FRXYZ2600042"
    assert client.post("/api/sorties/tracks", json={"title": "x", "isrc": "nope"}).status_code == 400
    assert client.get("/api/sorties/plan-check?date=2027-01-13").json()["is_friday"] is False

    for tab in ["infos", "splits", "plan", "fichiers", "paroles"]:
        assert client.get(f"/sorties/morceaux/{tid}?tab={tab}").status_code == 200

    # splits
    body = {"split_date": "2026-11-30", "instrumental": False, "contributors": [
        {"legal_name": "Loïs", "artist_name": "Jédusor", "roles": ["auteur", "interprète"],
         "lyrics_share": 100, "music_share": 50, "master_share": 100},
        {"artist_name": "Nomad", "roles": ["beatmaker"], "lyrics_share": 0, "music_share": 40, "master_share": 0}]}
    r = client.put(f"/api/sorties/tracks/{tid}/splits", json=body)
    assert r.status_code == 200 and r.json()["validation"]["ok"] is False
    body["contributors"][1]["music_share"] = 50
    assert client.put(f"/api/sorties/tracks/{tid}/splits", json=body).json()["validation"]["ok"] is True
    r = client.get(f"/sorties/morceaux/{tid}/split.pdf")
    assert r.status_code == 200 and r.content.startswith(b"%PDF") and len(r.content) > 3000

    # plan
    release = planner.next_friday(date.today())
    r = client.post("/api/sorties/plans", json={"track_id": tid, "release_date": release.isoformat()})
    assert r.status_code == 201, r.text
    pid = r.json()["id"]
    assert r.json()["tasks"] > 20
    plan = service.get_plan(pid)
    assert service.get_track(tid)["release_date"] == release.isoformat()
    master = next(t for t in plan["tasks"] if t["title"] == "Finaliser le master")
    assert master["due_date"] == (release - timedelta(days=35)).isoformat()
    for vue in ["timeline", "semaines"]:
        page = client.get(f"/sorties/plans/{pid}?vue={vue}")
        assert page.status_code == 200 and "Test sortie" in page.text
    assert "Test sortie" in client.get("/sorties").text

    # tâches
    r = client.put(f"/api/sorties/tasks/{master['id']}", json={"status": "fait"})
    assert r.json()["progress"]["done"] == 1
    r = client.post(f"/api/sorties/plans/{pid}/tasks", json={"title": "Live Insta", "category": "Contenu",
                                                              "due_date": release.isoformat()})
    assert r.status_code == 201 and r.json()["offset_days"] == 0
    moved = release + timedelta(days=7)
    client.put(f"/api/sorties/plans/{pid}", json={"release_date": moved.isoformat()})
    master2 = service.get_task(master["id"])
    assert master2["due_date"] == (moved - timedelta(days=35)).isoformat()

    # .ics
    r = client.get(f"/sorties/plans/{pid}/plan.ics")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/calendar")
    assert b"\r\nUID:sorties-task-" in r.content and r.content.endswith(b"END:VCALENDAR\r\n")
    assert client.get("/sorties/calendrier.ics").status_code == 200

    # accueil & recherche
    overdue = client.post(f"/api/sorties/plans/{pid}/tasks", json={"title": "Tâche en retard",
                          "due_date": (date.today() - timedelta(days=2)).isoformat()}).json()
    cards = service.today_cards()
    assert any(c["title"] == "Tâche en retard" and c["tone"] == "bad" for c in cards)
    assert any(c.get("tone") == "accent" for c in cards)
    assert client.get("/").status_code == 200
    titles = [x["title"] for x in client.get("/api/search?q=Nomad").json()]
    assert "Nomad" in titles and "Test sortie" in titles
    assert any(x["title"] == "Jeune Star II" for x in service.search("jeune star"))
    client.delete(f"/api/sorties/tasks/{overdue['id']}")

    # modèles
    r = client.post(f"/api/sorties/plans/{pid}/template?name=Mon%20modèle")
    tpl = r.json()["id"]
    assert client.get(f"/sorties/modeles?id={tpl}").status_code == 200
    assert client.post(f"/api/sorties/templates/{tpl}/duplicate").status_code == 201
    assert client.put(f"/api/sorties/templates/{tpl}", json={"name": "Vide", "tasks": []}).status_code == 400
    assert client.delete(f"/api/sorties/templates/{tpl}").json()["ok"]

    # licence
    lic = {**service.license_defaults("stems", "vente"), "beat_title": "Test sortie", "track_id": tid,
           "licensee_artist": "MC Test"}
    r = client.post("/api/sorties/licenses", json=lic)
    assert r.status_code == 201, r.text
    lid = r.json()["id"]
    page = client.get(f"/sorties/licences/{lid}")
    assert page.status_code == 200 and "Article 1" in page.text and "juriste" in page.text
    r = client.get(f"/sorties/licences/{lid}/contrat.pdf")
    assert r.content.startswith(b"%PDF") and len(r.content) > 3000
    assert "Test sortie" in client.get("/sorties/licences").text

    # projet
    r = client.post("/api/sorties/projects", json={"title": "EP Test", "kind": "ep"})
    prj = r.json()["id"]
    assert client.put(f"/api/sorties/projects/{prj}/tracks", json={"track_ids": [tid]}).json()["tracks"][0]["id"] == tid
    assert client.get(f"/sorties/projets/{prj}").status_code == 200

    # nettoyage
    assert client.delete(f"/api/sorties/licenses/{lid}").json()["ok"]
    assert client.delete(f"/api/sorties/projects/{prj}").json()["ok"]
    assert client.delete(f"/api/sorties/tracks/{tid}").json()["ok"]
    assert db.row("SELECT COUNT(*) AS n FROM sorties_plans WHERE id = ?", [pid])["n"] == 0
    assert client.get(f"/sorties/morceaux/{tid}").status_code == 404
