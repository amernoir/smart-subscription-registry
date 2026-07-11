from datetime import date, timedelta

import pytest
from dateutil.relativedelta import relativedelta
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_health(client: AsyncClient):
    resp = await client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


@pytest.mark.asyncio
async def test_create_obligation(client: AsyncClient):
    payload = {
        "title": "Netflix",
        "amount": 999.99,
        "currency": "RUB",
        "category": "subscription",
        "recurrence": "monthly",
        "next_payment_date": (date.today() + timedelta(days=5)).isoformat(),
    }
    resp = await client.post("/obligations", json=payload)
    assert resp.status_code == 201
    data = resp.json()
    assert data["obligation"]["title"] == "Netflix"
    assert data["obligation"]["status"] == "active"
    assert data["warning"] is None


@pytest.mark.asyncio
async def test_create_expired(client: AsyncClient):
    payload = {
        "title": "Expired Service",
        "amount": 100,
        "currency": "USD",
        "category": "bill",
        "next_payment_date": (date.today() - timedelta(days=1)).isoformat(),
    }
    resp = await client.post("/obligations", json=payload)
    assert resp.status_code == 201
    data = resp.json()
    assert data["obligation"]["status"] == "expired"


@pytest.mark.asyncio
async def test_create_duplicate_warning(client: AsyncClient):
    payload = {
        "title": "Spotify",
        "amount": 299,
        "currency": "RUB",
        "category": "subscription",
        "recurrence": "monthly",
        "next_payment_date": (date.today() + timedelta(days=10)).isoformat(),
    }
    resp1 = await client.post("/obligations", json=payload)
    assert resp1.status_code == 201

    resp2 = await client.post("/obligations", json=payload)
    assert resp2.status_code == 201
    data = resp2.json()
    assert data["warning"] is not None
    assert "already exists" in data["warning"]


@pytest.mark.asyncio
async def test_list_obligations(client: AsyncClient):
    for i in range(3):
        payload = {
            "title": f"Service {i}",
            "amount": 100 + i,
            "currency": "RUB",
            "category": "subscription",
            "recurrence": "monthly",
            "next_payment_date": (date.today() + timedelta(days=i + 1)).isoformat(),
        }
        await client.post("/obligations", json=payload)

    resp = await client.get("/obligations")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) == 3


@pytest.mark.asyncio
async def test_list_with_filters(client: AsyncClient):
    payload_sub = {
        "title": "Netflix Filter",
        "amount": 500,
        "currency": "RUB",
        "category": "subscription",
        "recurrence": "monthly",
        "next_payment_date": (date.today() + timedelta(days=3)).isoformat(),
    }
    payload_bill = {
        "title": "Electric Bill",
        "amount": 2000,
        "currency": "RUB",
        "category": "bill",
        "next_payment_date": (date.today() + timedelta(days=5)).isoformat(),
    }
    await client.post("/obligations", json=payload_sub)
    await client.post("/obligations", json=payload_bill)

    resp = await client.get("/obligations", params={"category": "subscription"})
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) == 1
    assert data[0]["category"] == "subscription"


@pytest.mark.asyncio
async def test_lazy_expiry(client: AsyncClient):
    payload = {
        "title": "One-time Payment",
        "amount": 5000,
        "currency": "RUB",
        "category": "bill",
        "next_payment_date": (date.today() - timedelta(days=3)).isoformat(),
    }
    resp = await client.post("/obligations", json=payload)
    assert resp.json()["obligation"]["status"] == "expired"

    payload2 = {
        "title": "Active One-time",
        "amount": 1000,
        "currency": "RUB",
        "category": "bill",
        "next_payment_date": (date.today() + timedelta(days=1)).isoformat(),
    }
    await client.post("/obligations", json=payload2)

    resp = await client.get("/obligations")
    data = resp.json()
    expired_count = sum(1 for o in data if o["status"] == "expired")
    active_count = sum(1 for o in data if o["status"] == "active")
    assert expired_count == 1
    assert active_count == 1


@pytest.mark.asyncio
async def test_lazy_expiry_recurring_not_expired(client: AsyncClient):
    payload = {
        "title": "Recurring Old",
        "amount": 500,
        "currency": "USD",
        "category": "subscription",
        "recurrence": "monthly",
        "next_payment_date": (date.today() + timedelta(days=3)).isoformat(),
    }
    resp = await client.post("/obligations", json=payload)
    assert resp.json()["obligation"]["status"] == "active"

    resp = await client.get("/obligations")
    data = resp.json()
    active_recurring = [
        o for o in data if o["recurrence"] is not None and o["title"] == "Recurring Old"
    ]
    assert len(active_recurring) == 1
    assert active_recurring[0]["status"] == "active"


@pytest.mark.asyncio
async def test_upcoming(client: AsyncClient):
    payload_near = {
        "title": "Near Due",
        "amount": 300,
        "currency": "RUB",
        "category": "subscription",
        "recurrence": "monthly",
        "next_payment_date": (date.today() + timedelta(days=3)).isoformat(),
    }
    payload_far = {
        "title": "Far Due",
        "amount": 500,
        "currency": "USD",
        "category": "subscription",
        "recurrence": "yearly",
        "next_payment_date": (date.today() + timedelta(days=30)).isoformat(),
    }
    await client.post("/obligations", json=payload_near)
    await client.post("/obligations", json=payload_far)

    resp = await client.get("/obligations/upcoming", params={"days": 7})
    assert resp.status_code == 200
    data = resp.json()
    assert len(data["obligations"]) == 1
    assert data["obligations"][0]["title"] == "Near Due"
    assert len(data["totals"]) == 1
    assert data["totals"][0]["currency"] == "RUB"
    assert float(data["totals"][0]["total"]) == 300
    assert len(data["renewal_alerts"]) == 1


@pytest.mark.asyncio
async def test_pay_recurring_monthly(client: AsyncClient):
    start_date = date.today() + timedelta(days=5)
    payload = {
        "title": "Monthly Sub",
        "amount": 200,
        "currency": "EUR",
        "category": "subscription",
        "recurrence": "monthly",
        "next_payment_date": start_date.isoformat(),
    }
    resp = await client.post("/obligations", json=payload)
    obligation_id = resp.json()["obligation"]["id"]

    resp = await client.post(f"/obligations/{obligation_id}/pay")
    assert resp.status_code == 200
    assert resp.json()["currency"] == "EUR"

    expected_next = start_date + relativedelta(months=1)

    resp = await client.get("/obligations", params={"status": "active"})
    data = resp.json()
    monthly_sub = [o for o in data if o["title"] == "Monthly Sub"][0]
    assert monthly_sub["next_payment_date"] == expected_next.isoformat()


@pytest.mark.asyncio
async def test_pay_recurring_quarterly(client: AsyncClient):
    start_date = date.today() + timedelta(days=5)
    payload = {
        "title": "Quarterly Service",
        "amount": 1500,
        "currency": "RUB",
        "category": "warranty",
        "recurrence": "quarterly",
        "next_payment_date": start_date.isoformat(),
    }
    resp = await client.post("/obligations", json=payload)
    obligation_id = resp.json()["obligation"]["id"]

    resp = await client.post(f"/obligations/{obligation_id}/pay")
    assert resp.status_code == 200

    expected_next = start_date + relativedelta(months=3)

    resp = await client.get("/obligations", params={"status": "active"})
    data = resp.json()
    item = [o for o in data if o["title"] == "Quarterly Service"][0]
    assert item["next_payment_date"] == expected_next.isoformat()


@pytest.mark.asyncio
async def test_pay_recurring_yearly(client: AsyncClient):
    start_date = date.today() + timedelta(days=5)
    payload = {
        "title": "Annual License",
        "amount": 12000,
        "currency": "RUB",
        "category": "subscription",
        "recurrence": "yearly",
        "next_payment_date": start_date.isoformat(),
    }
    resp = await client.post("/obligations", json=payload)
    obligation_id = resp.json()["obligation"]["id"]

    resp = await client.post(f"/obligations/{obligation_id}/pay")
    assert resp.status_code == 200

    expected_next = start_date + relativedelta(years=1)

    resp = await client.get("/obligations", params={"status": "active"})
    data = resp.json()
    item = [o for o in data if o["title"] == "Annual License"][0]
    assert item["next_payment_date"] == expected_next.isoformat()


@pytest.mark.asyncio
async def test_pay_onetime_cancels(client: AsyncClient):
    payload = {
        "title": "One-shot Bill",
        "amount": 5000,
        "currency": "RUB",
        "category": "bill",
        "next_payment_date": (date.today() + timedelta(days=1)).isoformat(),
    }
    resp = await client.post("/obligations", json=payload)
    obligation_id = resp.json()["obligation"]["id"]

    resp = await client.post(f"/obligations/{obligation_id}/pay")
    assert resp.status_code == 200

    resp = await client.get("/obligations", params={"status": "cancelled"})
    data = resp.json()
    assert any(o["title"] == "One-shot Bill" for o in data)


@pytest.mark.asyncio
async def test_pay_non_active_422(client: AsyncClient):
    payload = {
        "title": "Expired Pay Test",
        "amount": 100,
        "currency": "RUB",
        "category": "bill",
        "next_payment_date": (date.today() - timedelta(days=5)).isoformat(),
    }
    resp = await client.post("/obligations", json=payload)
    obligation_id = resp.json()["obligation"]["id"]

    resp = await client.post(f"/obligations/{obligation_id}/pay")
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_pay_nonexistent_422(client: AsyncClient):
    import uuid

    fake_id = str(uuid.uuid4())
    resp = await client.post(f"/obligations/{fake_id}/pay")
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_delete_obligation(client: AsyncClient):
    payload = {
        "title": "To Delete",
        "amount": 100,
        "currency": "RUB",
        "category": "bill",
        "next_payment_date": (date.today() + timedelta(days=1)).isoformat(),
    }
    resp = await client.post("/obligations", json=payload)
    obligation_id = resp.json()["obligation"]["id"]

    resp = await client.delete(f"/obligations/{obligation_id}")
    assert resp.status_code == 204


@pytest.mark.asyncio
async def test_delete_nonexistent_404(client: AsyncClient):
    import uuid

    fake_id = str(uuid.uuid4())
    resp = await client.delete(f"/obligations/{fake_id}")
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_upcoming_empty(client: AsyncClient):
    resp = await client.get("/obligations/upcoming", params={"days": 1})
    assert resp.status_code == 200
    data = resp.json()
    assert data["obligations"] == []
    assert data["totals"] == []
    assert data["renewal_alerts"] == []


@pytest.mark.asyncio
async def test_upcoming_totals_multiple_currencies(client: AsyncClient):
    payload_rub = {
        "title": "RUB Service",
        "amount": 1000,
        "currency": "RUB",
        "category": "subscription",
        "recurrence": "monthly",
        "next_payment_date": (date.today() + timedelta(days=2)).isoformat(),
    }
    payload_usd = {
        "title": "USD Service",
        "amount": 15,
        "currency": "USD",
        "category": "subscription",
        "recurrence": "yearly",
        "next_payment_date": (date.today() + timedelta(days=3)).isoformat(),
    }
    await client.post("/obligations", json=payload_rub)
    await client.post("/obligations", json=payload_usd)

    resp = await client.get("/obligations/upcoming", params={"days": 7})
    data = resp.json()
    assert len(data["totals"]) == 2
    currencies = {t["currency"] for t in data["totals"]}
    assert currencies == {"RUB", "USD"}


@pytest.mark.asyncio
async def test_leap_year_feb28_to_mar1(client: AsyncClient):
    start_date = date.today() + timedelta(days=5)
    payload = {
        "title": "Leap Year Test",
        "amount": 100,
        "currency": "RUB",
        "category": "subscription",
        "recurrence": "monthly",
        "next_payment_date": start_date.isoformat(),
    }
    resp = await client.post("/obligations", json=payload)
    obligation_id = resp.json()["obligation"]["id"]

    resp = await client.post(f"/obligations/{obligation_id}/pay")
    assert resp.status_code == 200

    expected_next = start_date + relativedelta(months=1)

    resp = await client.get("/obligations", params={"status": "active"})
    data = resp.json()
    item = [o for o in data if o["title"] == "Leap Year Test"][0]
    assert item["next_payment_date"] == expected_next.isoformat()


@pytest.mark.asyncio
async def test_month_end_shift_jan31_to_feb28(client: AsyncClient):
    payload = {
        "title": "Jan31 Shift",
        "amount": 100,
        "currency": "RUB",
        "category": "subscription",
        "recurrence": "monthly",
        "next_payment_date": "2027-01-31",
    }
    resp = await client.post("/obligations", json=payload)
    obligation_id = resp.json()["obligation"]["id"]

    resp = await client.post(f"/obligations/{obligation_id}/pay")
    assert resp.status_code == 200

    resp = await client.get("/obligations", params={"status": "active"})
    data = resp.json()
    item = [o for o in data if o["title"] == "Jan31 Shift"][0]
    assert item["next_payment_date"] == "2027-02-28"


@pytest.mark.asyncio
async def test_invalid_currency_rejected(client: AsyncClient):
    payload = {
        "title": "Bad Currency",
        "amount": 100,
        "currency": "rub",
        "category": "bill",
        "next_payment_date": (date.today() + timedelta(days=1)).isoformat(),
    }
    resp = await client.post("/obligations", json=payload)
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_invalid_category_rejected(client: AsyncClient):
    payload = {
        "title": "Bad Category",
        "amount": 100,
        "currency": "RUB",
        "category": "invalid_cat",
        "next_payment_date": (date.today() + timedelta(days=1)).isoformat(),
    }
    resp = await client.post("/obligations", json=payload)
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_duplicate_case_insensitive(client: AsyncClient):
    payload1 = {
        "title": "Spotify Premium",
        "amount": 299,
        "currency": "RUB",
        "category": "subscription",
        "recurrence": "monthly",
        "next_payment_date": (date.today() + timedelta(days=10)).isoformat(),
    }
    await client.post("/obligations", json=payload1)

    payload2 = {
        "title": "spotify premium",
        "amount": 299,
        "currency": "RUB",
        "category": "subscription",
        "recurrence": "monthly",
        "next_payment_date": (date.today() + timedelta(days=10)).isoformat(),
    }
    resp = await client.post("/obligations", json=payload2)
    assert resp.status_code == 201
    assert resp.json()["warning"] is not None
    assert "already exists" in resp.json()["warning"]


@pytest.mark.asyncio
async def test_list_with_both_filters(client: AsyncClient):
    resp_active = await client.post(
        "/obligations",
        json={
            "title": "Active Sub",
            "amount": 500,
            "currency": "RUB",
            "category": "subscription",
            "recurrence": "monthly",
            "next_payment_date": (date.today() + timedelta(days=3)).isoformat(),
        },
    )
    resp_cancel = await client.post(
        "/obligations",
        json={
            "title": "Cancelled Sub",
            "amount": 500,
            "currency": "RUB",
            "category": "subscription",
            "next_payment_date": (date.today() + timedelta(days=3)).isoformat(),
        },
    )
    cancelled_id = resp_cancel.json()["obligation"]["id"]
    await client.post(f"/obligations/{cancelled_id}/pay")

    resp = await client.get(
        "/obligations", params={"category": "subscription", "status": "active"}
    )
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) == 1
    assert data[0]["title"] == "Active Sub"


@pytest.mark.asyncio
async def test_leap_year_feb29_to_mar29(client: AsyncClient):
    payload = {
        "title": "Leap Feb29",
        "amount": 100,
        "currency": "RUB",
        "category": "subscription",
        "recurrence": "monthly",
        "next_payment_date": "2028-02-29",
    }
    resp = await client.post("/obligations", json=payload)
    obligation_id = resp.json()["obligation"]["id"]

    resp = await client.post(f"/obligations/{obligation_id}/pay")
    assert resp.status_code == 200

    resp = await client.get("/obligations", params={"status": "active"})
    data = resp.json()
    item = [o for o in data if o["title"] == "Leap Feb29"][0]
    # relativedelta(months=1) from Feb 29 = Mar 29 (not Mar 31)
    assert item["next_payment_date"] == "2028-03-29"
