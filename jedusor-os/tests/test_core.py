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
