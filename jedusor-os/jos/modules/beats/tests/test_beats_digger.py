"""Digger : filtres, score explicable, diversité, et exécution complète avec yt_dlp simulé."""
from datetime import date

import pytest

from beats_synth import chords, drums, write_wav
from jos import db
from jos.modules.beats import digger, service, worker, youtube

TODAY = date(2026, 11, 30)
SETTINGS = {**service.DEFAULTS}


def ctx(**kw):
    return digger.ScoreContext(today=TODAY, settings={**SETTINGS, **kw.pop("settings", {})}, **kw)


def cand(**kw):
    base = {"video_id": "abcdefghijk", "url": "https://www.youtube.com/watch?v=abcdefghijk", "title": "Ninho Type Beat - Nuit",
            "channel": "ProdA", "duration": 180, "views": 5000, "upload_date": "2026-11-29"}
    return {**base, **kw}


def test_filters():
    s = {**SETTINGS}
    assert digger.filter_reason(cand(), s, set()) is None
    assert digger.filter_reason(cand(duration=60), s, set()) == "duree"
    assert digger.filter_reason(cand(duration=3600), s, set()) == "duree"
    assert digger.filter_reason(cand(title="Ninho type beat (Slowed + Reverb)"), s, set()) == "mots_exclus"
    assert digger.filter_reason(cand(title="Jul type beat 1 HOUR"), s, set()) == "mots_exclus"
    assert digger.filter_reason(cand(), s, {"abcdefghijk"}) == "deja_vue"
    assert digger.filter_reason(cand(live=True), s, set()) == "live"
    # Mots exclus = mots entiers : « remix » n'exclut pas « Premixage ».
    assert digger.filter_reason(cand(title="Premixage dark beat"), s, set()) is None


def test_score_freshness_and_views():
    fresh, reasons = digger.score_candidate(cand(upload_date="2026-11-30", views=10000), ctx())
    old, _ = digger.score_candidate(cand(upload_date="2026-10-01", views=10000), ctx())
    assert fresh > old
    labels = [r["label"] for r in reasons]
    assert "Publiée aujourd'hui" in labels and any("vues/jour" in l for l in labels)
    assert sum(r["points"] for r in reasons) == pytest.approx(fresh, abs=0.2)


def test_score_bonuses_are_explained():
    c = cand(title="Dark Piano Type Beat 140 BPM Am")
    base, _ = digger.score_candidate(c, ctx())
    boosted, reasons = digger.score_candidate(c, ctx(settings={"bonus_keywords": "dark, piano", "target_bpm_min": 65,
                                                               "target_bpm_max": 75, "target_keys": "8A"},
                                                     favorite_channels={"proda"}))
    kinds = {r["kind"]: r for r in reasons}
    assert kinds["keywords"]["points"] == 12
    assert kinds["favorite"]["points"] == 15
    assert "half-time" in kinds["bpm"]["label"] and kinds["bpm"]["points"] > 0
    assert kinds["key"]["points"] == 8
    assert boosted > base


def test_score_penalizes_recent_channel():
    a, _ = digger.score_candidate(cand(), ctx())
    b, reasons = digger.score_candidate(cand(), ctx(recent_channels={"proda": 3}))
    assert b == pytest.approx(a - 12, abs=0.2)
    assert any(r["kind"] == "recent" for r in reasons)


def test_pick_diversity():
    scored = [{"video_id": f"v{i}", "channel": ch, "score": s, "reasons": []}
              for i, (ch, s) in enumerate([("A", 90), ("A", 88), ("A", 87), ("B", 80), ("C", 70)])]
    chosen = digger.pick(scored, 4, max_per_channel=2)
    chans = [c["channel"] for c in chosen]
    assert chans[0] == "A" and chans.count("A") == 2
    assert chans.index("B") < chans.index("A", 1)  # 88-12 = 76 < 80 : B passe devant le 2e A
    second_a = [c for c in chosen if c["channel"] == "A"][1]
    assert any(r["kind"] == "diversity" for r in second_a["reasons"])


# --------------------------------------------------------------------------- yt_dlp simulé

def _entry(i, channel, title=None, duration=170):
    vid = f"vid{i:08d}"
    return {"id": vid, "title": title or f"{channel} type beat {i}", "channel": channel, "duration": duration,
            "view_count": 1000 * (i + 1), "url": f"https://www.youtube.com/watch?v={vid}"}


class FakeYDL:
    """Imite yt_dlp.YoutubeDL : recherche, chaîne, infos, téléchargement (écrit un vrai fichier audio)."""
    calls: list = []
    audio = None

    def __init__(self, opts):
        self.opts = opts

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def extract_info(self, url, download=False):
        FakeYDL.calls.append((url, download))
        if url.startswith("ytsearchdate"):
            return {"_type": "playlist", "entries": [
                _entry(1, "ProdA"), _entry(2, "ProdA"), _entry(3, "ProdB"),
                _entry(4, "ProdC", title="Ninho type beat slowed reverb"),
                _entry(5, "ProdD", duration=40), _entry(6, "ProdE")]}
        if url.endswith("/videos"):
            return {"_type": "playlist", "channel": "FavBeats", "channel_url": "https://www.youtube.com/@favbeats",
                    "entries": [{**_entry(7, None), "channel": None}]}
        vid = url.split("v=")[-1]
        n = int(vid[3:])
        info = {**_entry(n, "ProdA" if n < 3 else "ProdB" if n == 3 else "ProdE" if n == 6 else "FavBeats"),
                "upload_date": f"202611{30 - n:02d}"}
        if n == 7:
            info["channel_url"] = "https://www.youtube.com/@favbeats"
        if download:
            dest = self.opts["paths"]["home"]
            path = f"{dest}/{vid}.mp3"
            import shutil
            shutil.copy(FakeYDL.audio, path)
            for hook in self.opts.get("progress_hooks", []):
                hook({"status": "downloading", "downloaded_bytes": 50, "total_bytes": 100})
                hook({"status": "finished"})
            info["requested_downloads"] = [{"filepath": path}]
        return info


@pytest.fixture
def fake_ytdlp(monkeypatch, tmp_path_factory):
    d = tmp_path_factory.mktemp("audio")
    dr = drums(140, 20, half_time=True)
    ch = chords([["A", "C", "E"], ["D", "F", "A"], ["E", "G", "B"]], chord_seconds=60 / 140 * 4, repeats=4)
    n = min(dr.size, ch.size)
    FakeYDL.audio = str(write_wav(d / "src.wav", 0.6 * dr[:n] + 0.5 * ch[:n]))
    FakeYDL.calls = []
    monkeypatch.setattr(youtube, "YoutubeDL", FakeYDL)
    monkeypatch.setattr(youtube, "ffmpeg_path", lambda: "/usr/bin/ffmpeg")
    return FakeYDL


def test_dig_end_to_end(client, fake_ytdlp):
    for t in ("beats_selection_items", "beats_selections", "beats_sources", "beats_seen", "beats_jobs"):
        db.execute(f"DELETE FROM {t}")
    service.save_settings({"dig_count": 4, "dig_max_per_channel": 1, "analysis_seconds": 20})
    digger.add_source("query", "Ninho type beat")
    digger.add_source("channel", "@favbeats", favorite=True)

    sel = digger.run(today=TODAY)
    assert sel["status"] == "done", sel["message"]
    items = sel["items"]
    titles = [i["title"] for i in items]
    assert len(items) == 4
    assert not any("slowed" in t for t in titles)              # mots exclus
    assert "vid00000005" not in [i["video_id"] for i in items]  # trop court
    assert len({i["channel"] for i in items}) == 4              # 1 par chaîne
    fav = next(i for i in items if i["channel"] == "FavBeats")
    assert any(r["kind"] == "favorite" for r in fav["reasons"])
    assert sel["stats"]["filtres"]["mots_exclus"] == 1

    # Relancer sans force ne refait rien ; la file contient 4 téléchargements.
    assert len(digger.run(today=TODAY)["items"]) == 4
    assert worker.job_counts()["queued"] == 4

    assert worker.drain() == 4
    sel = digger.get_selection(TODAY.isoformat())
    for it in sel["items"]:
        t = it["track"]
        assert t and t["file_exists"] and t["origin"] == "digger"
        assert abs(t["bpm"] - 140) <= 2 and t["camelot"] == "8A"
        assert t["filename"].endswith("[140 BPM] [Am].mp3")
        assert it["job"]["status"] == "done"

    # Garder depuis la sélection se répercute sur la prod.
    first = sel["items"][0]
    digger.set_decision(first["id"], "gardee")
    assert service.get_track(first["track"]["id"])["status"] == "gardee"

    # Les vidéos sont « vues » : un nouveau run forcé n'en reprend aucune.
    again = digger.run(force=True, today=TODAY)
    assert len(again["items"]) == 4

    cards = service.today_cards()
    assert cards  # (la date du jour réelle peut différer de TODAY : on vérifie juste que ça ne plante pas)


def test_dig_without_sources(client):
    db.execute("DELETE FROM beats_sources")
    with pytest.raises(digger.DigError):
        digger.run(today=TODAY)


def test_dig_source_error_is_reported(client, monkeypatch):
    db.execute("DELETE FROM beats_sources")
    db.execute("DELETE FROM beats_selections WHERE day = '2026-12-01'")
    digger.add_source("query", "Jul type beat")

    def boom(*a, **k):
        raise youtube.YouTubeError("YouTube injoignable : vérifie ta connexion internet")
    monkeypatch.setattr(youtube, "search", boom)
    sel = digger.run(today=date(2026, 12, 1))
    assert sel["status"] == "error" and "injoignable" in sel["message"]


def test_is_due(client):
    from datetime import datetime
    db.execute("DELETE FROM beats_sources")
    assert not digger.is_due(datetime(2030, 1, 1, 9, 0))
    digger.add_source("query", "dark trap type beat 2026")
    service.save_settings({"dig_time": "08:00", "dig_enabled": True})
    assert not digger.is_due(datetime(2030, 1, 1, 7, 59))
    assert digger.is_due(datetime(2030, 1, 1, 8, 0))
    service.save_settings({"dig_enabled": False})
    assert not digger.is_due(datetime(2030, 1, 1, 9, 0))
    service.save_settings({"dig_enabled": True})


def test_youtube_helpers():
    assert youtube.split_urls("https://youtu.be/abcdefghijk, youtube.com/watch?v=zzzzzzzzzzz\nfoo") == [
        "https://youtu.be/abcdefghijk", "https://youtube.com/watch?v=zzzzzzzzzzz"]
    assert youtube.video_id_from_url("https://www.youtube.com/watch?v=abcdefghijk&list=PL1") == "abcdefghijk"
    assert youtube.is_collection_url("https://www.youtube.com/playlist?list=PL123")
    assert not youtube.is_collection_url("https://www.youtube.com/watch?v=abcdefghijk&list=PL1")
    assert youtube.channel_url("@prodx") == "https://www.youtube.com/@prodx/videos"
    assert youtube.channel_url("https://www.youtube.com/@prodx/featured") == "https://www.youtube.com/@prodx/videos"
    assert "connexion" in youtube.clean_error("ERROR: Unable to download webpage: <urlopen error [Errno -2] Name or service not known>")
    assert youtube.clean_error("ERROR: [youtube] x: Video unavailable").startswith("Vidéo indisponible")
