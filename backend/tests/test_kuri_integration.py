from database import get_db
from models import Member, ChitFund, DrawResult
from test_draw_guard import pay_month
from auth import get_current_user_id
from main import app


def test_protected_endpoint_requires_authentication(client):
    app.dependency_overrides.pop(get_current_user_id, None)
    response = client.get("/api/chits")
    assert response.status_code == 401
    app.dependency_overrides[get_current_user_id] = lambda: "organizer-1"


def test_create_activate_draw_and_payments_flow(client, test_db):
    response = client.post("/api/chits", json={
        "name": "Integration Kuri",
        "description": "test",
        "monthly_amount": 1000,
        "currency": "INR",
        "total_members": 3,
        "organizer_name": "Organizer",
        "organizer_email": "organizer@example.com",
        "organizer_country": "IN",
        "organizer_wins_first": True,
    })
    assert response.status_code == 200
    chit = response.json()
    chit_id = chit["id"]
    assert chit["duration_months"] == 3
    assert chit["current_month"] == 0

    for index in range(2):
        response = client.post(
            f"/api/chits/{chit_id}/members",
            json={
                "name": f"Member {index + 1}",
                "email": f"member{index + 1}@example.com",
                "country": "IN",
            },
        )
        assert response.status_code == 200

    response = client.get(f"/api/chits/{chit_id}")
    assert response.status_code == 200
    assert response.json()["status"] == "active"
    assert response.json()["current_month"] == 1

    # Month 1 contributions open as soon as the chit is active.
    response = client.get(f"/api/chits/{chit_id}/payments")
    assert response.status_code == 200
    payments = response.json()
    assert len(payments) == 3
    assert {payment["month"] for payment in payments} == {1}
    assert all(payment["is_paid"] is False for payment in payments)

    # The draw waits until every member has paid for month 1.
    response = client.post(
        f"/api/chits/{chit_id}/draw",
        json={"expected_month": 1},
    )
    assert response.status_code == 409
    assert "Member 1" in response.json()["detail"]

    for payment in payments:
        marked = client.patch(f"/api/chits/{chit_id}/payments/{payment['id']}/mark-paid")
        assert marked.status_code == 200

    response = client.post(
        f"/api/chits/{chit_id}/draw",
        json={"expected_month": 1},
    )
    assert response.status_code == 200
    draw = response.json()
    assert draw["month"] == 1
    assert draw["winner_name"] == "Organizer"

    # Month 2 contributions open right after the month 1 draw.
    response = client.get(f"/api/chits/{chit_id}/payments")
    payments = response.json()
    assert len(payments) == 6
    assert all(p["is_paid"] for p in payments if p["month"] == 1)
    assert not any(p["is_paid"] for p in payments if p["month"] == 2)


def test_stale_draw_request_cannot_advance_to_next_month(client, test_db):
    response = client.post("/api/chits", json={
        "name": "Stale Draw Kuri",
        "monthly_amount": 500,
        "currency": "INR",
        "total_members": 2,
        "organizer_name": "Organizer",
        "organizer_email": "organizer2@example.com",
        "organizer_country": "IN",
        "organizer_wins_first": True,
    })
    assert response.status_code == 200
    chit_id = response.json()["id"]

    response = client.post(
        f"/api/chits/{chit_id}/members",
        json={
            "name": "Member",
            "email": "member@example.com",
            "country": "IN",
        },
    )
    assert response.status_code == 200
    pay_month(test_db, chit_id, 1)

    first = client.post(
        f"/api/chits/{chit_id}/draw",
        json={"expected_month": 1},
    )
    assert first.status_code == 200

    stale = client.post(
        f"/api/chits/{chit_id}/draw",
        json={"expected_month": 1},
    )
    assert stale.status_code == 409
    assert "stale" in stale.json()["detail"]

    chit = test_db.query(ChitFund).filter(ChitFund.id == chit_id).one()
    draws = test_db.query(DrawResult).filter(DrawResult.chit_fund_id == chit_id).all()
    assert chit.current_month == 2
    assert len(draws) == 1


def test_public_invite_preview_does_not_require_auth_or_expose_member_data(client, test_db):
    response = client.post("/api/chits", json={
        "name": "Invite Preview Kuri",
        "monthly_amount": 750,
        "currency": "INR",
        "total_members": 2,
        "organizer_name": "Organizer",
        "organizer_email": "organizer3@example.com",
        "organizer_country": "IN",
        "organizer_wins_first": True,
    })
    assert response.status_code == 200
    chit_id = response.json()["id"]

    app.dependency_overrides.pop(get_current_user_id, None)
    preview = client.get(f"/api/invites/{chit_id}")
    assert preview.status_code == 200
    data = preview.json()
    assert data["name"] == "Invite Preview Kuri"
    assert data["member_count"] == 1
    assert "organizer_name" in data
    assert "organizer_email" not in data
    assert "members" not in data
    assert "payments" not in data
    assert "draws" not in data
    app.dependency_overrides[get_current_user_id] = lambda: "organizer-1"


def test_chit_response_tells_caller_their_role(client, test_db):
    """Member ids are not login ids, so the server must say who the caller is."""
    response = client.post("/api/chits", json={
        "name": "Viewer Kuri",
        "monthly_amount": 500,
        "currency": "INR",
        "total_members": 3,
        "organizer_name": "Organizer",
        "organizer_email": "organizer@example.com",
        "organizer_country": "IN",
    })
    assert response.status_code == 200
    chit = response.json()
    assert chit["is_organizer"] is True
    assert chit["my_member_id"] == chit["organizer_id"]

    member_response = client.post(
        f"/api/chits/{chit['id']}/members",
        json={"name": "Member", "email": "member@example.com", "country": "IN"},
    )
    member_id = member_response.json()["id"]
    member = test_db.query(Member).filter(Member.id == member_id).first()
    member.user_id = "member-1"
    test_db.commit()

    app.dependency_overrides[get_current_user_id] = lambda: "member-1"
    try:
        as_member = client.get(f"/api/chits/{chit['id']}").json()
        assert as_member["is_organizer"] is False
        assert as_member["my_member_id"] == member_id

        listed = client.get("/api/chits").json()
        assert [c["my_member_id"] for c in listed] == [member_id]
    finally:
        app.dependency_overrides[get_current_user_id] = lambda: "organizer-1"
