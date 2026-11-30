def test_home_renders(client):
    r = client.get("/")
    assert r.status_code == 200
    assert "Jédusor" in r.text


def test_health_lists_modules(client):
    data = client.get("/api/health").json()
    assert data["ok"] is True


def test_search_without_query_lists_modules(client):
    assert isinstance(client.get("/api/search").json(), list)


def test_settings_and_404(client):
    assert client.get("/reglages").status_code == 200
    assert client.get("/nope").status_code == 404
    assert client.get("/api/nope").json()["detail"]


def test_filters():
    from jos.ui import eur, compact, date_fr, duration
    assert eur(1234.5) == "1 234,50 €"
    assert compact(12500) == "12,5 k"
    assert date_fr("2026-11-30") == "30 nov. 2026"
    assert duration(125) == "2:05"


def test_capture_unknown_kind(client):
    r = client.post("/api/capture", json={"kind": "inconnu"})
    assert r.status_code == 422
    assert isinstance(client.get("/api/capture/kinds").json(), list)


def test_cors_only_for_extensions(client):
    ok = client.options("/api/capture", headers={"Origin": "chrome-extension://abcdefghijklmnopabcdefghijklmnop",
                                                  "Access-Control-Request-Method": "POST"})
    assert ok.headers.get("access-control-allow-origin", "").startswith("chrome-extension://")
    bad = client.options("/api/capture", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"})
    assert "access-control-allow-origin" not in bad.headers


def test_module_static_files_are_served(client):
    from jos.app import MODULES
    for meta in MODULES:
        static = meta["path"] / "static"
        files = [f for f in static.iterdir() if f.is_file()] if static.is_dir() else []
        if files:
            assert client.get(f"/static/{meta['slug']}/{files[0].name}").status_code == 200, meta["slug"]
    assert client.get("/static/os.css").status_code == 200
