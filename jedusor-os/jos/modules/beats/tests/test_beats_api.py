"""API HTTP : page /beats (vide et remplie), CRUD bibliothèque, filtres, audio, exports, sources, réglages."""
import json

import pytest

from beats_synth import chords, drums, write_wav
from jos import db
from jos.modules.beats import service, worker


@pytest.fixture
def clean(client):
    for t in ("beats_selection_items", "beats_selections", "beats_sources", "beats_seen", "beats_jobs",
              "beats_tracks", "beats_folders"):
        db.execute(f"DELETE FROM {t}")
    return client


def _add(path, title, bpm=None, camelot=None, **kw):
    tid = service.create_track(path, title=title, origin=kw.pop("origin", "youtube"), channel=kw.pop("channel", "Prod"))
    if bpm:
        from jos.modules.beats import keys
        tonic, mode = keys.parse_camelot(camelot)
        service.save_analysis(tid, {"bpm": bpm, "bpm_alt": bpm / 2 if bpm >= 110 else bpm * 2, "bpm_confidence": 0.8,
                                    "key_tonic": tonic, "key_mode": mode, "key_confidence": 0.6, "camelot": camelot,
                                    "loudness": -9.5, "loudness_unit": "LUFS", "energy": 70, "duration": 150,
                                    "peaks": [0.1, 1.0, 0.5]})
    return tid


def test_page_renders_empty(clean):
    r = clean.get("/beats")
    assert r.status_code == 200
    assert "Beat Digger" in r.text and "Configure le digger" in r.text
    assert "licence" in r.text
    assert clean.get("/beats?day=2020-01-01").status_code == 200
    assert clean.get("/beats/assets/beats.js").status_code == 200
    assert "text/css" in clean.get("/beats/assets/beats.css").headers["content-type"]
    assert clean.get("/beats/assets/..%2Fservice.py").status_code == 404


def test_page_renders_with_data(clean, tmp_path):
    f = write_wav(tmp_path / "a.wav", drums(140, 4))
    tid = _add(f, "Nuit Type Beat", 140, "8A")
    db.execute("INSERT INTO beats_sources (kind, value, label) VALUES ('query', 'Ninho type beat', 'Ninho')")
    from datetime import date
    sid = db.execute("INSERT INTO beats_selections (day, status, message) VALUES (?, 'done', '2 prods')",
                     (date.today().isoformat(),))
    reasons = json.dumps([{"kind": "fresh", "label": "Publiée il y a 1 j", "points": 26.2}])
    db.execute("""INSERT INTO beats_selection_items (selection_id, rank, video_id, title, channel, url, score, reasons, track_id, duration)
                  VALUES (?, 1, 'abcdefghijk', 'Nuit Type Beat', 'ProdA', 'https://www.youtube.com/watch?v=abcdefghijk', 82, ?, ?, 150)""",
               (sid, reasons, tid))
    db.execute("""INSERT INTO beats_selection_items (selection_id, rank, video_id, title, channel, url, score, reasons)
                  VALUES (?, 2, 'zzzzzzzzzzz', 'Pas encore là', 'ProdB', 'https://www.youtube.com/watch?v=zzzzzzzzzzz', 50, '[]')""",
               (sid,))
    r = clean.get("/beats")
    assert r.status_code == 200
    assert "Nuit Type Beat" in r.text and "La mineur · Am" in r.text and "8A" in r.text
    assert "Publiée il y a 1 j" in r.text and "Non téléchargée" in r.text
    # Intégrations noyau
    home = clean.get("/")
    assert "prods sélectionnées" in home.text
    results = clean.get("/api/search?q=Nuit").json()
    assert any(x["url"] == f"/beats?track={tid}" for x in results)


def test_library_crud_and_filters(clean, tmp_path):
    a = _add(write_wav(tmp_path / "a.wav", drums(140, 4)), "Dark Nuit", 140, "8A")
    b = _add(write_wav(tmp_path / "b.wav", drums(90, 4)), "Boom Bap Soleil", 90, "9B")
    c = _add(write_wav(tmp_path / "c.wav", drums(72, 4)), "Lent", 72, "3A")

    items = clean.get("/api/beats/tracks").json()["items"]
    assert {i["id"] for i in items} == {a, b, c}
    assert clean.get("/api/beats/tracks?q=soleil").json()["items"][0]["id"] == b
    ids = lambda qs: {i["id"] for i in clean.get(f"/api/beats/tracks?{qs}").json()["items"]}
    assert ids("bpm_min=130&bpm_max=150") == {a}
    assert ids("bpm_min=65&bpm_max=75") == {c}
    assert ids("bpm_min=65&bpm_max=75&halftime=true") == {a, c}
    assert ids("key=Am") == {a}
    assert ids(f"compat={a}") == set()       # aucune autre prod en 8A / 7A / 9A / 8B
    assert ids("compat=8A") == {a}           # 9B n'est pas compatible avec 8A (8B, 7A, 9A le sont)
    assert ids("compat=9A") == {a, b}         # 8A voisin, 9B relatif
    assert ids("compat=8B") == {a, b}         # 8A relatif, 9B voisin

    r = clean.patch(f"/api/beats/tracks/{a}", json={"favorite": True, "rating": 4, "status": "gardee", "tags": "Dark, piano, dark"})
    assert r.status_code == 200
    t = r.json()
    assert t["favorite"] and t["rating"] == 4 and t["status"] == "gardee" and t["tags"] == "dark, piano"
    assert ids("favorite=true") == {a}
    assert ids("min_rating=3") == {a}
    assert ids("status=gardee") == {a}
    assert ids("tag=piano") == {a}
    assert clean.patch(f"/api/beats/tracks/{a}", json={"rating": 9}).status_code == 400
    assert clean.patch(f"/api/beats/tracks/{a}", json={"status": "nope"}).status_code == 400
    assert clean.patch("/api/beats/tracks/999999", json={"rating": 1}).status_code == 404
    fixed = clean.patch(f"/api/beats/tracks/{c}", json={"camelot": "F#m", "bpm": 144}).json()
    assert fixed["camelot"] == "11A" and fixed["bpm"] == 144 and fixed["bpm_alt"] == 72

    detail = clean.get(f"/api/beats/tracks/{a}").json()
    assert detail["peaks"] == [0.1, 1.0, 0.5] and detail["key_label"] == "La mineur · Am"
    assert detail["compatible"] == ["8A", "7A", "9A", "8B"]

    # Audio en streaming avec Range
    full = clean.get(f"/api/beats/tracks/{a}/audio")
    assert full.status_code == 200 and full.headers["content-type"].startswith("audio/")
    part = clean.get(f"/api/beats/tracks/{a}/audio", headers={"Range": "bytes=0-99"})
    assert part.status_code == 206 and len(part.content) == 100

    # Finder : no-op hors macOS, réponse propre
    assert clean.post(f"/api/beats/tracks/{a}/reveal").status_code == 200

    # Exports
    csv = clean.get("/api/beats/export.csv").text
    assert csv.startswith("﻿Titre;") and "Dark Nuit" in csv and "8A" in csv
    fav = clean.post("/api/beats/export/favorites").json()
    assert fav["copied"] == 1
    from pathlib import Path
    assert (Path(fav["path"]) / "a.wav").exists()

    # Suppression : référence seule, puis avec fichier (fichier géré)
    path_b = Path(service.get_track(b)["path"])
    assert clean.delete(f"/api/beats/tracks/{b}").json()["file_deleted"] is False
    assert path_b.exists()
    assert clean.get(f"/api/beats/tracks/{b}").status_code == 404


def test_import_upload_and_analyze(clean, tmp_path):
    dr = drums(90, 12)
    ch = chords([["C", "E", "G"], ["F", "A", "C"], ["G", "B", "D"], ["C", "E", "G"]], chord_seconds=60 / 90 * 4, repeats=2)
    n = min(dr.size, ch.size)
    f = write_wav(tmp_path / "ma prod.wav", 0.6 * dr[:n] + 0.5 * ch[:n])
    r = clean.post("/api/beats/import", files=[("files", ("ma prod.wav", f.read_bytes(), "audio/wav")),
                                                ("files", ("notes.txt", b"x", "text/plain"))])
    assert r.status_code == 200, r.text
    body = r.json()
    assert len(body["added"]) == 1 and body["skipped"] == ["notes.txt"]
    tid = body["added"][0]
    assert clean.get(f"/api/beats/tracks/{tid}").json()["analysis_status"] == "pending"
    assert clean.get("/api/beats/jobs").json()["counts"]["queued"] == 1
    worker.drain()
    t = clean.get(f"/api/beats/tracks/{tid}").json()
    assert t["analysis_status"] == "done" and abs(t["bpm"] - 90) <= 2 and t["camelot"] == "8B"
    assert t["origin"] == "import" and t["managed"]
    assert clean.post("/api/beats/import", files=[("files", ("a.txt", b"x", "text/plain"))]).status_code == 400


def test_watched_folder(clean, tmp_path):
    folder = tmp_path / "Prods"
    (folder / "sub").mkdir(parents=True)
    write_wav(folder / "one.wav", drums(140, 6))
    write_wav(folder / "sub" / "two.wav", drums(100, 6))
    (folder / ".cache.wav").write_bytes(b"")
    r = clean.post("/api/beats/scan", json={"path": str(folder), "watch": True}).json()
    assert r["added"] == 2 and r["total"] == 2
    assert clean.post("/api/beats/scan", json={"path": str(folder), "watch": True}).json()["added"] == 0
    tracks = clean.get("/api/beats/tracks?origin=dossier").json()["items"]
    assert len(tracks) == 2 and all(not t["managed"] for t in tracks)
    assert all(t["path"].startswith(str(folder.resolve())) for t in tracks)   # référencés, pas copiés
    worker.drain()
    folders = clean.get("/api/beats/folders").json()
    assert folders[0]["tracks"] == 2
    write_wav(folder / "three.wav", drums(120, 6))
    assert clean.post(f"/api/beats/folders/{folders[0]['id']}/rescan").json()["added"] == 1
    # Un fichier référencé n'est jamais supprimé du disque.
    t = tracks[0]
    clean.delete(f"/api/beats/tracks/{t['id']}?delete_file=true")
    from pathlib import Path
    assert Path(t["path"]).exists()
    assert clean.post("/api/beats/scan", json={"path": "/nulle/part"}).status_code == 400


def test_download_queue(clean):
    assert clean.post("/api/beats/download", json={"urls": "pas un lien"}).status_code == 400
    r = clean.post("/api/beats/download", json={"urls": "https://youtu.be/abcdefghijk\nhttps://www.youtube.com/playlist?list=PL1", "format": "wav"}).json()
    assert r["count"] == 2
    jobs = clean.get("/api/beats/jobs").json()
    assert jobs["counts"]["queued"] == 2 and jobs["items"][0]["options"]["format"] == "wav"
    jid = jobs["items"][0]["id"]
    clean.post(f"/api/beats/jobs/{jid}/cancel")
    clean.post(f"/api/beats/jobs/{jid}/retry")
    assert clean.get("/api/beats/jobs").json()["counts"]["queued"] == 2
    clean.post(f"/api/beats/jobs/{jid}/cancel")
    assert clean.post("/api/beats/jobs/clear").json()["deleted"] == 1


def test_download_errors_are_readable(clean, monkeypatch):
    from jos.modules.beats import youtube

    class Broken:
        def __init__(self, opts): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def extract_info(self, url, download=False):
            raise Exception("ERROR: [youtube] abcdefghijk: Video unavailable. This video has been removed")
    monkeypatch.setattr(youtube, "YoutubeDL", Broken)
    monkeypatch.setattr(youtube, "ffmpeg_path", lambda: "/usr/bin/ffmpeg")
    clean.post("/api/beats/download", json={"urls": "https://youtu.be/abcdefghijk"})
    worker.drain()
    job = clean.get("/api/beats/jobs").json()["items"][0]
    assert job["status"] == "error" and job["message"].startswith("Vidéo indisponible")

    monkeypatch.setattr(youtube, "ffmpeg_path", lambda: None)
    clean.post("/api/beats/download", json={"urls": "https://youtu.be/bbbbbbbbbbb"})
    worker.drain()
    job = clean.get("/api/beats/jobs").json()["items"][0]
    assert "brew install ffmpeg" in job["message"]


def test_sources_crud(clean):
    r = clean.post("/api/beats/sources", json={"kind": "query", "value": "Jul type beat"})
    assert r.status_code == 200
    assert clean.post("/api/beats/sources", json={"kind": "query", "value": "Jul type beat"}).status_code == 400
    ch = clean.post("/api/beats/sources", json={"kind": "channel", "value": "https://www.youtube.com/@prodx", "favorite": True}).json()
    assert ch["value"] == "https://www.youtube.com/@prodx/videos" and ch["label"] == "@prodx" and ch["favorite"] == 1
    assert clean.post("/api/beats/sources", json={"kind": "channel", "value": "nimporte quoi"}).status_code == 400
    assert clean.patch(f"/api/beats/sources/{ch['id']}", json={"enabled": False}).json()["enabled"] == 0
    assert len(clean.get("/api/beats/sources").json()) == 2
    clean.delete(f"/api/beats/sources/{ch['id']}")
    assert len(clean.get("/api/beats/sources").json()) == 1


def test_settings(clean):
    s = clean.get("/api/beats/settings").json()["settings"]
    assert s["bpm_min"] == 70 and s["dig_count"] >= 1
    r = clean.put("/api/beats/settings", json={"dig_time": "7:30", "target_keys": "Am, 9a", "audio_format": "wav"})
    assert r.status_code == 200
    s = r.json()["settings"]
    assert s["dig_time"] == "07:30" and s["target_keys"] == "8A, 9A" and s["audio_format"] == "wav"
    assert clean.put("/api/beats/settings", json={"dig_time": "25:00"}).status_code == 400
    assert clean.put("/api/beats/settings", json={"bpm_min": 100, "bpm_max": 120}).status_code == 400
    clean.put("/api/beats/settings", json={"audio_format": "mp3", "dig_count": 10, "analysis_seconds": 90})


def test_dig_endpoint_requires_source(clean):
    assert clean.post("/api/beats/dig").status_code == 400


def test_capture_youtube_queues_download(client):
    r = client.post("/api/capture", json={"kind": "youtube", "url": "https://www.youtube.com/watch?v=abc123XYZ00", "title": "Test type beat"})
    assert r.status_code == 200 and r.json()["ok"], r.text
    bad = client.post("/api/capture", json={"kind": "youtube", "url": "https://example.com"})
    assert bad.json()["ok"] is False
