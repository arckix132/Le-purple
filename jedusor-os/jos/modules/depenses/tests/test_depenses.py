from datetime import date

from jos.modules.depenses import service


def test_to_cents():
    assert service.to_cents("21,60") == 2160
    assert service.to_cents("1 234,5 €") == 123450
    assert service.to_cents(25.79) == 2579
    assert service.to_cents("") == 0


def test_add_period_clamps_month_end():
    assert service.add_period(date(2026, 1, 31), "month") == date(2026, 2, 28)
    assert service.add_period(date(2026, 11, 30), "quarter") == date(2027, 2, 28)
    assert service.add_period(date(2026, 12, 18), "year") == date(2027, 12, 18)
    assert service.add_period(date(2026, 12, 28), "week") == date(2027, 1, 4)


def test_roll_forward():
    assert service.roll_forward("2026-10-18", "month", date(2026, 11, 30)) == "2026-12-18"
    assert service.roll_forward("2026-12-18", "month", date(2026, 11, 30)) == "2026-12-18"


def test_monthly_equivalent():
    assert service.monthly_cents({"amount_cents": 12000, "period": "year"}) == 1000
    assert service.monthly_cents({"amount_cents": 3000, "period": "quarter"}) == 1000


def test_subscription_crud_and_paid(client):
    r = client.post("/api/depenses/subscriptions", json={"name": "Splice", "amount": "12,99", "period": "month",
                                                         "next_renewal": "2099-01-15", "category": "Musique & studio"})
    sub_id = r.json()["id"]
    assert client.post("/api/depenses/subscriptions", json={"name": ""}).status_code == 422
    paid = client.post(f"/api/depenses/subscriptions/{sub_id}/paid").json()
    assert paid == {"paid_on": "2099-01-15", "next_renewal": "2099-02-15"}
    exps = service.list_expenses(2099)
    assert exps[0]["label"] == "Splice" and exps[0]["amount_cents"] == 1299
    csv_text = client.get("/api/depenses/expenses.csv?year=2099").text
    assert "Splice" in csv_text and "12,99" in csv_text
    assert client.put(f"/api/depenses/subscriptions/{sub_id}", json={"name": "Splice", "amount": "14", "period": "month"}).status_code == 200
    assert client.delete(f"/api/depenses/subscriptions/{sub_id}").json()["ok"]


def test_expense_validation(client):
    assert client.post("/api/depenses/expenses", json={"label": "Micro", "amount": "0"}).status_code == 422
    assert client.post("/api/depenses/expenses", json={"label": "Micro", "amount": "149", "day": "2026-11-02"}).status_code == 200


def test_pages_render(client):
    for tab in ("abonnements", "depenses", "analyse"):
        r = client.get(f"/depenses?tab={tab}")
        assert r.status_code == 200, r.text
    assert "Claude Pro" in client.get("/depenses").text  # seed


def test_today_cards_and_search(client):
    assert isinstance(service.today_cards(), list)
    assert any(item["title"] == "Claude Pro" for item in service.search("Claude"))
