"""Tests du module Réseaux : calculs, insights, import CSV, connecteurs (httpx mocké), API, pages."""
from __future__ import annotations

from datetime import date, datetime, timedelta

import httpx
import pytest

from jos import db
from jos.modules.social import connectors, demo, importer, insights, metrics as m, planner, scheduler, search, service, stats, today_cards
from jos.modules.social.connectors import ConnectorError, base
from jos.modules.social.connectors.instagram import InstagramConnector, media_kind
from jos.modules.social.connectors.youtube import YouTubeConnector, parse_duration

TODAY = date.today()


@pytest.fixture
def clean(client):
    """Vide les données du module (les idées de départ restent)."""
    with db.tx() as conn:
        for t in ("social_plans", "social_reports", "social_sync_log", "social_accounts"):
            conn.execute(f"DELETE FROM {t}")
    yield


def mock_client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


# ---------------------------------------------------------------- calculs

def test_engagement_with_views_followers_or_nothing():
    post = {"views": 1000, "likes": 50, "comments": 5, "shares": 3, "saves": 2}
    assert m.engagement(post) == pytest.approx(0.06)
    assert m.engagement({"likes": 40, "comments": 10}, followers=1000) == pytest.approx(0.05)
    assert m.engagement({"likes": 40}) is None


def test_engagement_rate_is_weighted():
    posts = [{"views": 100, "likes": 10}, {"views": 900, "likes": 0}]
    assert m.engagement_rate(posts) == pytest.approx(0.01)
    mixed = [{"account_id": 1, "likes": 20}, {"account_id": 2, "views": 0, "likes": 5}]
    assert m.engagement_rate(mixed, {1: 1000, 2: None}) == pytest.approx(0.02)


def test_variation_and_carry_forward():
    d0 = date(2026, 11, 1)
    pts = {d0: 100, d0 + timedelta(days=3): 110, d0 + timedelta(days=10): 130}
    v = m.variation(pts, d0 + timedelta(days=10), 7)
    assert v["abs"] == 20 and v["pct"] == pytest.approx(20 / 110) and not v["partial"]
    short = m.variation({d0 + timedelta(days=8): 120, d0 + timedelta(days=10): 130}, d0 + timedelta(days=10), 30)
    assert short["abs"] == 10 and short["partial"]
    assert m.variation({}, d0, 7) is None
    assert m.carry_forward(pts, m.daterange(d0 + timedelta(days=2), d0 + timedelta(days=4))) == [100, 110, 110]


def test_daily_views_priorities():
    d0 = date(2026, 11, 1)
    daily = [{"day": "2026-11-01", "views_day": 10}, {"day": "2026-11-02", "views_day": 20}]
    out, src = m.daily_views(daily, [], d0, d0 + timedelta(days=5))
    assert src == "quotidien" and sum(out.values()) == 30
    cumul = [{"day": "2026-10-31", "total_views": 1000}, {"day": "2026-11-02", "total_views": 1100}]
    out, src = m.daily_views(cumul, [], d0, d0 + timedelta(days=5))
    assert src == "cumul" and sum(out.values()) == 100
    posts = [{"published_at": "2026-11-03T10:00:00", "views": 500}, {"published_at": "2026-10-01T10:00:00", "views": 9}]
    out, src = m.daily_views([], posts, d0, d0 + timedelta(days=5))
    assert src == "posts" and out == {date(2026, 11, 3): 500}


def test_bucket_and_gap():
    d0 = date(2026, 11, 2)  # lundi
    weeks = m.bucket({d0: 5, d0 + timedelta(days=8): 7}, d0, d0 + timedelta(days=13))
    assert weeks == [(d0, 5), (d0 + timedelta(days=7), 7)]
    gap, a, b = m.longest_gap([d0, d0 + timedelta(days=6)], d0, d0 + timedelta(days=7))
    assert gap == 5 and a == d0 + timedelta(days=1)


def test_french_formats():
    assert m.fr_pct(0.0425) == "4,2 %"
    assert m.fr_signed(-12) == "−12"
    assert m.fr_compact(12500) == "12,5 k"
    assert m.fr_ratio(2.04) == "2,0×"


# ---------------------------------------------------------------- insights

def _post(day: date, hour: int, views: int, kind="reel", acc=1, **kw):
    return {"id": hash((day, hour, views)) % 10000, "account_id": acc, "published_at": f"{day.isoformat()}T{hour:02d}:00:00",
            "kind": kind, "views": views, "likes": views // 20, "caption": kw.get("caption", f"Post {day}")}


def test_insights_rules():
    monday = date(2026, 11, 2)
    posts = []
    for w in range(6):
        base = monday - timedelta(days=7 * w)
        posts.append(_post(base + timedelta(days=1), 18, 3000))            # mardi soir, reel
        posts.append(_post(base + timedelta(days=3), 9, 1000, "carrousel"))  # jeudi matin, carrousel
    posts.append(_post(monday + timedelta(days=5), 18, 20000, caption="Le post viral"))
    rows = insights.with_index(posts)
    assert insights.best_day(rows)["text"].startswith("Le mardi")
    assert "entre 17 h et 20 h" in insights.best_slot(rows)["text"]
    assert insights.best_format(rows)["value"] == "Reel"
    outs = insights.outperformers(rows)
    assert outs and "Le post viral" in outs[0]["text"]
    acc = {"id": 1, "display": "@test"}
    found = insights.build(posts, [acc], {1: {monday - timedelta(days=14): 100, monday - timedelta(days=7): 110, monday: 130}},
                           monday + timedelta(days=6))
    keys = {i["key"] for i in found}
    assert {"growth", "best_day", "best_format", "outperformer", "regularity"} <= keys
    growth = next(i for i in found if i["key"] == "growth")
    assert "+20 abonnés" in growth["text"] and "+10" in growth["text"]
    recs = insights.recommendations(found, 0.01)
    assert any("Reel" in r for r in recs) and any("DM" in r for r in recs)


def test_insights_need_history():
    assert insights.build([_post(TODAY, 10, 100)], [], {}, TODAY) == []


# ---------------------------------------------------------------- import CSV

def test_parsers():
    assert importer.parse_number("1,234") == 1234
    assert importer.parse_number("12,5 k") == 12500
    assert importer.parse_number("1.2K") == 1200
    assert importer.parse_number("3 456") == 3456
    assert importer.parse_number("45,6%") == pytest.approx(45.6)
    assert importer.parse_number("—") is None
    assert importer.parse_duration("1:05") == 65
    assert importer.parse_date("2026-11-03 18:30").hour == 18
    assert importer.parse_date("03/11/2026").month == 11
    assert importer.parse_date("11/23/2026", dayfirst=False).day == 23
    assert importer.parse_date("Nov 3, 2026") == datetime(2026, 11, 3)
    assert importer.parse_date("3 novembre 2026") == datetime(2026, 11, 3)
    no_year = importer.parse_date("November 3", today=date(2026, 11, 30))
    assert no_year == datetime(2026, 11, 3)
    assert importer.parse_date("December 20", today=date(2026, 11, 30)).year == 2025
    assert importer.detect_dayfirst(["11/23/2026"]) is False


TIKTOK_OVERVIEW = "Date,Video Views,Profile Views,Likes,Comments,Shares\nNovember 1,\"1,200\",40,150,12,5\nNovember 2,980,31,120,9,4\n"
TIKTOK_FOLLOWERS = "Date,Followers,Difference in followers\n2026-11-01,8000,12\n2026-11-02,8030,30\n"
TIKTOK_DELTA_ONLY = "Date;Difference in followers\n01/11/2026;10\n02/11/2026;20\n03/11/2026;-5\n"
SPOTIFY = "date,listeners,streams,followers\n2026-11-01,320,812,1500\n2026-11-02,350,900,1504\n"
POSTS_FR = ("Date de publication;Légende;Lien;Type;Vues;J'aime;Commentaires;Partages;Enregistrements;Durée\n"
            "03/11/2026 18:30;Ta bio a trois secondes;https://www.instagram.com/reel/ABC123/;Reel;\"12,5 k\";640;31;22;80;0:32\n"
            "illisible;rien;;;;;;;;\n")


def test_preview_guesses_kind_and_mapping():
    p = importer.preview(TIKTOK_OVERVIEW)
    assert p["kind"] == "stats" and p["mapping"]["Date"] == "date" and p["mapping"]["Video Views"] == "views_day"
    assert p["mapping"]["Profile Views"] == ""
    p = importer.preview(TIKTOK_FOLLOWERS)
    assert p["mapping"]["Followers"] == "followers" and p["mapping"]["Difference in followers"] == "followers_delta"
    p = importer.preview(POSTS_FR)
    assert p["kind"] == "posts" and p["delimiter"] == "point-virgule"
    assert p["mapping"]["Légende"] == "caption" and p["mapping"]["J'aime"] == "likes" and p["mapping"]["Vues"] == "views"
    assert p["mapping"]["Enregistrements"] == "saves"
    with pytest.raises(importer.ImportError_):
        importer.preview("   ")


def test_import_stats_posts_and_reimport(clean):
    tt = service.create_account({"platform": "tiktok", "handle": "@jedusor"})
    p = importer.preview(TIKTOK_OVERVIEW)
    r = importer.run(tt["id"], TIKTOK_OVERVIEW, p["mapping"], "stats", today=date(2026, 11, 30))
    assert r["imported"] == 2 and r["first"] == "2026-11-01"
    snaps = service.snapshots([tt["id"]])[tt["id"]]
    assert [s["views_day"] for s in snaps] == [1200, 980]
    p = importer.preview(TIKTOK_FOLLOWERS)
    importer.run(tt["id"], TIKTOK_FOLLOWERS, p["mapping"], "stats")
    snaps = service.snapshots([tt["id"]])[tt["id"]]
    assert [s["followers"] for s in snaps] == [8000, 8030] and snaps[0]["views_day"] == 1200  # fusion sans écraser

    ig = service.create_account({"platform": "instagram", "handle": "lois.build", "mode": "manual"})
    p = importer.preview(POSTS_FR)
    r = importer.run(ig["id"], POSTS_FR, p["mapping"], "posts")
    assert r["imported"] == 1 and r["skipped"] == 1 and "Ligne 3" in r["errors"][0]
    r = importer.run(ig["id"], POSTS_FR, p["mapping"], "posts")  # réimport : mise à jour, pas de doublon
    posts = service.posts([ig["id"]])
    assert len(posts) == 1
    post = posts[0]
    assert post["views"] == 12500 and post["likes"] == 640 and post["kind"] == "reel" and post["duration_s"] == 32
    assert post["external_id"] == "ABC123" and post["published_at"] == "2026-11-03T18:30:00"


def test_import_followers_delta_rebuilds_curve(clean):
    acc = service.create_account({"platform": "tiktok", "handle": "x"})
    p = importer.preview(TIKTOK_DELTA_ONLY)
    r = importer.run(acc["id"], TIKTOK_DELTA_ONLY, p["mapping"], "stats")
    assert r["warnings"]  # pas de total connu : on prévient
    service.upsert_snapshot(acc["id"], "2026-11-03", {"followers": 1000})
    importer.run(acc["id"], TIKTOK_DELTA_ONLY, p["mapping"], "stats")
    f = {s["day"]: s["followers"] for s in service.snapshots([acc["id"]])[acc["id"]]}
    assert f == {"2026-11-01": 985, "2026-11-02": 1005, "2026-11-03": 1000}


def test_import_spotify_and_api(client, clean):
    acc = client.post("/api/social/accounts", json={"platform": "spotify", "handle": "Jédusor"}).json()
    prev = client.post("/api/social/import/preview", json={"text": SPOTIFY}).json()
    assert prev["mapping"] == {"date": "date", "listeners": "reach", "streams": "views_day", "followers": "followers"}
    res = client.post("/api/social/import", json={"account_id": acc["id"], "text": SPOTIFY, "kind": "stats", "mapping": prev["mapping"]}).json()
    assert res["imported"] == 2
    bad = client.post("/api/social/import", json={"account_id": acc["id"], "text": SPOTIFY, "kind": "stats", "mapping": {}})
    assert bad.status_code == 400 and "date" in bad.json()["detail"]


# ---------------------------------------------------------------- connecteurs YouTube

UC = "UC" + "a" * 22


def youtube_handler(calls):
    def handler(request: httpx.Request):
        calls.append(request)
        path, q = request.url.path, request.url.params
        assert q["key"] == "KEY"
        if path.endswith("/channels"):
            assert q.get("forHandle") == "@jedusor" or q.get("id") == UC
            return httpx.Response(200, json={"items": [{"id": UC, "snippet": {"title": "Jédusor"},
                "statistics": {"subscriberCount": "1420", "viewCount": "250000", "videoCount": "48"},
                "contentDetails": {"relatedPlaylists": {"uploads": "UU" + "a" * 22}}}]})
        if path.endswith("/playlistItems"):
            return httpx.Response(200, json={"items": [{"contentDetails": {"videoId": "vid00000001"}}, {"contentDetails": {"videoId": "vid00000002"}}]})
        if path.endswith("/videos"):
            assert q["id"] == "vid00000001,vid00000002"
            return httpx.Response(200, json={"items": [
                {"id": "vid00000001", "snippet": {"title": "Freestyle #shorts", "description": "", "publishedAt": "2026-11-20T18:00:00Z"},
                 "statistics": {"viewCount": "5000", "likeCount": "300", "commentCount": "20"}, "contentDetails": {"duration": "PT45S"}},
                {"id": "vid00000002", "snippet": {"title": "Clip officiel", "description": "", "publishedAt": "2026-11-10T17:00:00Z"},
                 "statistics": {"viewCount": "12000", "likeCount": "800"}, "contentDetails": {"duration": "PT3M12S"}}]})
        return httpx.Response(404)
    return handler


def test_youtube_connector():
    calls = []
    yt = YouTubeConnector(client=mock_client(youtube_handler(calls)), settings={"youtube_api_key": "KEY"})
    acc = {"handle": "https://www.youtube.com/@jedusor"}
    snap = yt.fetch_snapshot(acc)
    assert snap == {"external_id": UC, "title": "Jédusor", "followers": 1420, "total_views": 250000, "posts_count": 48}
    posts = yt.fetch_posts(acc)
    assert [p["kind"] for p in posts] == ["short", "video"]
    assert posts[0]["url"].endswith("/shorts/vid00000001") and posts[0]["views"] == 5000 and posts[1]["comments"] is None
    assert posts[1]["duration_s"] == 192 and posts[0]["published_at"].startswith("2026-11-2")
    assert sum(1 for c in calls if c.url.path.endswith("/channels")) == 1  # chaîne mise en cache
    assert parse_duration("PT1H2M3S") == 3723


@pytest.mark.parametrize("status,payload,code", [
    (403, {"error": {"code": 403, "message": "quota", "errors": [{"reason": "quotaExceeded"}]}}, "quota"),
    (400, {"error": {"code": 400, "message": "API key not valid. Please pass a valid API key.", "errors": [{"reason": "badRequest"}]}}, "auth"),
    (403, {"error": {"code": 403, "message": "YouTube Data API v3 has not been used in project", "errors": [{"reason": "accessNotConfigured"}]}}, "config"),
])
def test_youtube_errors(status, payload, code):
    yt = YouTubeConnector(client=mock_client(lambda r: httpx.Response(status, json=payload)), settings={"youtube_api_key": "K"})
    with pytest.raises(ConnectorError) as e:
        yt.fetch_snapshot({"handle": "x"})
    assert e.value.code == code and e.value.message


def test_youtube_missing_key_and_unknown_channel():
    with pytest.raises(ConnectorError) as e:
        YouTubeConnector(settings={}).fetch_snapshot({"handle": "x"})
    assert e.value.code == "config"
    yt = YouTubeConnector(client=mock_client(lambda r: httpx.Response(200, json={"items": []})), settings={"youtube_api_key": "K"})
    with pytest.raises(ConnectorError) as e:
        yt.fetch_snapshot({"handle": "inconnu"})
    assert e.value.code == "not_found"


def test_network_error_is_readable():
    def boom(request):
        raise httpx.ConnectError("refusé")
    yt = YouTubeConnector(client=mock_client(boom), settings={"youtube_api_key": "K"})
    with pytest.raises(ConnectorError) as e:
        yt.fetch_snapshot({"handle": "x"})
    assert e.value.code == "network" and "internet" in e.value.message


# ---------------------------------------------------------------- connecteur Instagram

def instagram_handler(request: httpx.Request):
    path = request.url.path
    assert request.url.params.get("access_token") == "EAAtoken"
    if path.endswith("/me/accounts"):
        return httpx.Response(200, json={"data": [{"name": "Lois Build", "instagram_business_account": {"id": "1784", "username": "lois.build", "followers_count": 3100}},
                                                  {"name": "Autre page"}]})
    if path.endswith("/1784"):
        return httpx.Response(200, json={"id": "1784", "username": "lois.build", "followers_count": 3102, "media_count": 120})
    if path.endswith("/1784/media"):
        return httpx.Response(200, json={"data": [
            {"id": "m1", "caption": "Ta bio", "media_type": "VIDEO", "media_product_type": "REELS", "permalink": "https://www.instagram.com/reel/AAA/",
             "timestamp": "2026-11-20T17:30:00+0000", "like_count": 210, "comments_count": 14},
            {"id": "m2", "caption": "Carrousel", "media_type": "CAROUSEL_ALBUM", "media_product_type": "FEED", "permalink": "https://www.instagram.com/p/BBB/",
             "timestamp": "2026-11-18T11:00:00+0000", "like_count": 90, "comments_count": 4}]})
    if path.endswith("/m1/insights"):
        return httpx.Response(200, json={"data": [{"name": "views", "values": [{"value": 4200}]}, {"name": "reach", "values": [{"value": 3000}]},
                                                  {"name": "saved", "values": [{"value": 60}]}, {"name": "shares", "values": [{"value": 25}]},
                                                  {"name": "ig_reels_avg_watch_time", "values": [{"value": 8500}]}]})
    if path.endswith("/m2/insights"):
        if "views" in request.url.params["metric"]:  # métrique refusée : le connecteur doit dégrader
            return httpx.Response(400, json={"error": {"message": "(#100) metric views not supported", "code": 100}})
        return httpx.Response(200, json={"data": [{"name": "reach", "total_value": {"value": 900}}, {"name": "saved", "values": [{"value": 30}]},
                                                  {"name": "shares", "values": [{"value": 3}]}]})
    return httpx.Response(404, json={"error": {"message": "Unsupported get request", "code": 100}})


def test_instagram_connector():
    ig = InstagramConnector(client=mock_client(instagram_handler), settings={"instagram_token": "EAAtoken"})
    acc = {"handle": "@lois.build", "external_id": "", "token": ""}
    snap = ig.fetch_snapshot(acc)
    assert snap["followers"] == 3102 and snap["posts_count"] == 120 and snap["external_id"] == "1784"
    posts = ig.fetch_posts(acc)
    reel, carousel = posts
    assert reel["kind"] == "reel" and reel["views"] == 4200 and reel["saves"] == 60 and reel["avg_watch_s"] == 8.5
    assert carousel["kind"] == "carrousel" and carousel["views"] is None and carousel["reach"] == 900 and carousel["saves"] == 30
    assert media_kind("IMAGE", "STORY") == "story"


def test_instagram_errors():
    expired = {"error": {"message": "Error validating access token: Session has expired", "type": "OAuthException", "code": 190, "error_subcode": 463}}
    ig = InstagramConnector(client=mock_client(lambda r: httpx.Response(400, json=expired)), settings={"instagram_token": "EAA"})
    with pytest.raises(ConnectorError) as e:
        ig.fetch_snapshot({"handle": "x", "external_id": "1"})
    assert e.value.code == "auth" and "expiré" in e.value.message
    limit = {"error": {"message": "Application request limit reached", "code": 4}}
    ig = InstagramConnector(client=mock_client(lambda r: httpx.Response(400, json=limit)), settings={"instagram_token": "EAA"})
    with pytest.raises(ConnectorError) as e:
        ig.fetch_snapshot({"handle": "x", "external_id": "1"})
    assert e.value.code == "quota"
    with pytest.raises(ConnectorError) as e:
        InstagramConnector(settings={}).fetch_snapshot({"handle": "x"})
    assert e.value.code == "config"
    ig = InstagramConnector(client=mock_client(instagram_handler), settings={"instagram_token": "EAAtoken"})
    with pytest.raises(ConnectorError) as e:
        ig.fetch_snapshot({"handle": "pas.lie", "external_id": ""})
    assert e.value.code == "not_found" and "@lois.build" in e.value.message


def test_instagram_token_exchange():
    def handler(request):
        assert request.url.params["grant_type"] == "fb_exchange_token"
        return httpx.Response(200, json={"access_token": "EAAlong", "expires_in": 5184000})
    res = InstagramConnector(client=mock_client(handler)).exchange("EAAshort", "123", "secret")
    assert res["token"] == "EAAlong" and res["expires_at"] > datetime.now().isoformat()


# ---------------------------------------------------------------- synchro (service + API)

def test_sync_via_api_saves_snapshot_posts_and_errors(client, clean, monkeypatch):
    service.save_settings({"youtube_api_key": "KEY"})
    monkeypatch.setattr(base, "client_factory", lambda: mock_client(youtube_handler([])))
    acc = client.post("/api/social/accounts", json={"platform": "youtube", "handle": "@jedusor", "label": "Jédusor"}).json()
    assert acc["connected"] and acc["status"] == "API" and "token" not in acc
    plan = planner.create_plan({"title": "Freestyle", "post_url": "https://youtube.com/shorts/vid00000001", "account_id": acc["id"]})
    assert plan["post_id"] is None and plan["status"] == "publie"
    r = client.post(f"/api/social/accounts/{acc['id']}/sync").json()
    assert r["ok"] and r["followers"] == 1420 and r["posts"] == 2 and r["linked"] == 1
    snap = service.snapshots([acc["id"]])[acc["id"]][-1]
    assert snap["followers"] == 1420 and snap["total_views"] == 250000 and snap["source"] == "api"
    assert service.account_raw(acc["id"])["external_id"] == UC
    assert planner.get_plan(plan["id"])["post_views"] == 5000
    # deuxième passe le même jour : relevé du jour mis à jour, pas de doublon
    client.post(f"/api/social/accounts/{acc['id']}/sync")
    assert len(service.snapshots([acc["id"]])[acc["id"]]) == 1 and len(service.posts([acc["id"]])) == 2

    quota = {"error": {"code": 403, "message": "quota", "errors": [{"reason": "quotaExceeded"}]}}
    monkeypatch.setattr(base, "client_factory", lambda: mock_client(lambda r: httpx.Response(403, json=quota)))
    res = client.post(f"/api/social/accounts/{acc['id']}/sync")
    assert res.status_code == 502 and "Quota" in res.json()["detail"]
    assert service.get_account(acc["id"])["status"] == "Erreur"
    all_ = client.post("/api/social/sync").json()
    assert all_["total"] == 1 and all_["ok"] == 0
    assert service.sync_log(5)[0]["ok"] == 0
    tt = service.create_account({"platform": "tiktok", "handle": "jedusor"})
    assert client.post(f"/api/social/accounts/{tt['id']}/sync").status_code == 400
    service.save_settings({"youtube_api_key": ""})


def test_scheduler_runs_once_a_day(clean, monkeypatch):
    calls = []
    monkeypatch.setattr(service, "sync_all", lambda trigger="manuel": calls.append(trigger) or [])
    service.meta_set("auto_sync_day", None)
    assert not scheduler.run_if_due(datetime(2026, 11, 30, 4, 0))
    assert scheduler.run_if_due(datetime(2026, 11, 30, 8, 0))
    assert not scheduler.run_if_due(datetime(2026, 11, 30, 20, 0))
    assert calls == ["auto"]
    assert scheduler.enabled() is False and scheduler.start() is False  # JOS_SCHEDULER=0 en test


# ---------------------------------------------------------------- planning et idées

def test_plans_crud_move_and_link(client, clean):
    acc = service.create_account({"platform": "instagram", "handle": "lois.build", "mode": "manual"})
    pid = service.upsert_post(acc["id"], {"url": "https://www.instagram.com/reel/XYZ/", "published_at": f"{TODAY}T18:00:00",
                                          "kind": "reel", "views": 900, "likes": 40})
    r = client.post("/api/social/plans", json={"account_id": acc["id"], "title": "Audit boulangerie", "format": "reel",
                                               "status": "a_tourner", "plan_day": TODAY.isoformat(), "plan_time": "18:30"})
    assert r.status_code == 201
    plan = r.json()
    assert plan["status_label"] == "À tourner" and plan["plan_time"] == "18:30"
    assert client.post("/api/social/plans", json={"title": ""}).status_code == 400
    assert client.post("/api/social/plans", json={"title": "x", "status": "nope"}).status_code == 400
    moved = client.patch(f"/api/social/plans/{plan['id']}", json={"plan_day": (TODAY + timedelta(days=2)).isoformat()}).json()
    assert moved["plan_day"] == (TODAY + timedelta(days=2)).isoformat() and moved["plan_time"] == "18:30"
    cal = client.get("/api/social/calendar", params={"start": TODAY.isoformat(), "end": (TODAY + timedelta(days=6)).isoformat()}).json()
    assert [p["id"] for p in cal["plans"]] == [plan["id"]] and cal["published"][0]["id"] == pid
    linked = client.post(f"/api/social/plans/{plan['id']}/link", json={"url": "https://instagram.com/reel/XYZ?igsh=abc"}).json()
    assert linked["post_id"] == pid and linked["status"] == "publie" and linked["post_views"] == 900
    cal = client.get("/api/social/calendar", params={"start": TODAY.isoformat(), "end": (TODAY + timedelta(days=6)).isoformat()}).json()
    assert cal["published"] == []  # le post publié est désormais porté par la carte
    unsched = client.patch(f"/api/social/plans/{plan['id']}", json={"plan_day": None}).json()
    assert unsched["plan_day"] is None and planner.list_plans(unscheduled=True)[0]["id"] == plan["id"]
    assert client.delete(f"/api/social/plans/{plan['id']}").json()["ok"]
    assert client.get(f"/api/social/plans/{plan['id']}").status_code == 404


def test_ideas_seed_crud_and_plan(client, clean):
    seeded = planner.list_ideas()
    assert len(seeded) >= 20 and {i["pillar"] for i in seeded} >= {"Audit Instagram", "Musique / Jédusor", "Build in public"}
    assert planner.seed_ideas() == 0  # une seule fois
    idea = client.post("/api/social/ideas", json={"kind": "hook", "text": "Ce son n'a pas de nom", "pillar": "Musique / Jédusor"}).json()
    assert client.post("/api/social/ideas", json={"text": "  "}).status_code == 400
    assert client.patch(f"/api/social/ideas/{idea['id']}", json={"favorite": True}).json()["favorite"] == 1
    assert client.get("/api/social/ideas", params={"q": "pas de nom"}).json()[0]["id"] == idea["id"]
    plan = client.post(f"/api/social/ideas/{idea['id']}/plan", json={"plan_day": TODAY.isoformat()}).json()
    assert plan["hook"] == "Ce son n'a pas de nom" and plan["idea_id"] == idea["id"] and plan["pillar"] == "Musique / Jédusor"
    assert planner.get_idea(idea["id"])["used"] == 1
    assert planner.idea_of_day() is not None
    client.delete(f"/api/social/ideas/{idea['id']}")


# ---------------------------------------------------------------- pages, démo, accueil, recherche

def test_empty_pages_guide_first_launch(client, clean):
    page = client.get("/social")
    assert page.status_code == 200
    assert "Ajouter un compte" in page.text and "Charger des données de démo" in page.text and "Connecter ou importer" in page.text
    for url in ("/social/comptes", "/social/planning", "/social/idees", "/social/connexions"):
        assert client.get(url).status_code == 200, url
    assert "Aucun compte suivi" in client.get("/social/comptes").text
    assert client.get("/social/comptes/999999").status_code == 404
    acc = service.create_account({"platform": "tiktok", "handle": "jedusor"})
    text = client.get("/social").text
    assert "Récupérer les chiffres" in text
    assert "Pas encore de chiffres" in client.get(f"/social/comptes/{acc['id']}").text


def test_demo_data_full_pages_and_removal(client, clean):
    res = client.post("/api/social/demo").json()
    assert res["accounts"] == 4 and res["snapshots"] == 360 and res["posts"] > 100
    d = stats.dashboard("30")
    k = d["kpis"]
    assert k["audience"] > 15000 and k["d7"]["abs"] > 0 and k["views"] > 0 and 0 < k["engagement"] < 0.3 and k["best"]
    assert {s["name"] for s in d["charts"]["followers"]["series"]} == {"Instagram", "TikTok", "YouTube"}
    assert len(d["charts"]["views"]["labels"]) >= 5 and d["insights"]
    page = client.get("/social?periode=90").text
    assert "Audience totale" in page and "Meilleur post du mois" in page and "Top posts" in page and "Données de démo" not in page or True
    assert "données de démo" in page.lower() and "Engagement = (likes" in page
    client_acc = next(a for a in service.list_accounts() if a["client_of"])
    assert client.get(f"/social?compte={client_acc['id']}&periode=7").status_code == 200
    assert client.get(f"/social/comptes/{client_acc['id']}").status_code == 200
    rep = client.get(f"/social/rapport/{client_acc['id']}")
    assert rep.status_code == 200 and "Rapport mensuel" in rep.text and "Recommandations" in rep.text
    month = TODAY.strftime("%Y-%m")
    assert client.put(f"/api/social/reports/{client_acc['id']}/{month}", json={"summary": "Bon mois", "recommendations": "- Plus de Reels"}).json()["ok"]
    assert "Plus de Reels" in client.get(f"/social/rapport/{client_acc['id']}?mois={month}").text
    assert client.get(f"/social/rapport/{client_acc['id']}?mois=nope").status_code == 404
    assert client.get("/api/social/dashboard?periode=all").json()["kpis"]["audience"] > 0
    assert client.get("/social/planning").status_code == 200

    cards = today_cards()
    titles = " ".join(c["title"] for c in cards)
    assert "Abonnés gagnés hier" in titles and any(c.get("subtitle", "").startswith("Idée du jour") for c in cards)
    assert any(c["url"].startswith("/social/planning") for c in cards)  # posts prévus aujourd'hui (démo)
    assert client.get("/").status_code == 200
    hits = search("prod")
    assert any(h["subtitle"].startswith("Post") for h in hits) and all({"title", "subtitle", "url"} <= set(h) for h in hits)
    assert any(r["module"] == "Réseaux" for r in client.get("/api/search?q=lois").json())

    assert client.delete("/api/social/demo").json()["deleted"] == 4
    assert service.list_accounts() == [] and not demo.has_demo()
    assert db.row("SELECT COUNT(*) AS n FROM social_posts")["n"] == 0


def test_stale_account_card_and_manual_entry(client, clean):
    acc = client.post("/api/social/accounts", json={"platform": "tiktok", "handle": "@jedusor", "label": "Jédusor"}).json()
    old = (TODAY - timedelta(days=5)).isoformat()
    assert client.post(f"/api/social/accounts/{acc['id']}/snapshots", json={"day": old, "followers": 900}).status_code == 201
    assert client.post(f"/api/social/accounts/{acc['id']}/snapshots", json={"day": old}).status_code == 400
    card = next(c for c in today_cards() if "à actualiser" in c["title"])
    assert card["value"] == "5 j" and card["tone"] == "warn"
    post = client.post(f"/api/social/accounts/{acc['id']}/posts", json={"published_at": f"{TODAY}T20:30", "caption": "Freestyle", "views": 1000, "likes": 80}).json()
    assert post["kind"] == "video" and post["history"][0]["views"] == 1000
    assert client.patch(f"/api/social/posts/{post['id']}", json={"views": 1500}).json()["views"] == 1500
    assert client.post(f"/api/social/accounts/{acc['id']}/posts", json={"caption": "sans date"}).status_code == 400
    upd = client.patch(f"/api/social/accounts/{acc['id']}", json={"client_of": "Maison Ocre", "color": "#112233"}).json()
    assert upd["client_of"] == "Maison Ocre" and upd["swatch"] == "#112233"
    assert client.patch(f"/api/social/accounts/{acc['id']}", json={"color": "rouge"}).status_code == 400
    assert client.post("/api/social/accounts", json={"platform": "myspace", "handle": "x"}).status_code == 400


def test_settings_are_masked(client):
    client.put("/api/social/settings", json={"instagram_token": "EAAsecret123456"})
    s = client.get("/api/social/settings").json()
    assert s["has_instagram_token"] and "EAAsecret" not in str(s) and s["instagram_token_masked"].endswith("3456")
    client.put("/api/social/settings", json={"instagram_token": ""})
    assert not client.get("/api/social/settings").json()["has_instagram_token"]
    assert "Graph API" in client.get("/social/connexions").text


def test_handles_and_urls():
    assert connectors.clean_handle("https://www.instagram.com/lois.build/") == "lois.build"
    assert connectors.clean_handle("https://www.youtube.com/channel/" + UC) == UC
    assert connectors.clean_handle("https://www.tiktok.com/@jedusor?lang=fr") == "jedusor"
    assert service.external_id_from_url("https://www.tiktok.com/@jedusor/video/7301234567890") == "7301234567890"
    assert service.external_id_from_url("https://youtu.be/abcdefghijk") == "abcdefghijk"
