"""A draft chit collects month 1 from joined members and can start early."""
from conftest import override_user
from auth import get_current_user_id
from main import app
from models import ChitFund, ChitStatus, Member, Payment


def as_user(user_id: str):
    app.dependency_overrides[get_current_user_id] = override_user(user_id)


def create_draft(client, total_members=5):
    response = client.post("/api/chits", json={
        "name": "Early Start Kuri",
        "monthly_amount": 10000,
        "currency": "INR",
        "total_members": total_members,
        "organizer_name": "Organizer",
        "organizer_email": "organizer@example.com",
        "organizer_country": "IN",
        "organizer_wins_first": True,
    })
    assert response.status_code == 200
    return response.json()["id"]


def add_members(client, chit_id, count):
    for index in range(count):
        response = client.post(f"/api/chits/{chit_id}/members", json={
            "name": f"Member {index + 1}",
            "email": f"member{index + 1}@example.com",
            "country": "IN",
        })
        assert response.status_code == 200


def month_one(client, chit_id):
    response = client.get(f"/api/chits/{chit_id}/payments")
    assert response.status_code == 200
    return [p for p in response.json() if p["month"] == 1]


def mark_all_paid(client, chit_id):
    for payment in month_one(client, chit_id):
        if not payment["is_paid"]:
            assert client.patch(
                f"/api/chits/{chit_id}/payments/{payment['id']}/mark-paid"
            ).status_code == 200


def test_draft_lists_a_month_one_payment_per_joined_member(client, test_db):
    chit_id = create_draft(client)
    assert len(month_one(client, chit_id)) == 1  # the organizer
    add_members(client, chit_id, 2)
    payments = month_one(client, chit_id)
    assert len(payments) == 3
    assert all(p["amount"] == 10000 and not p["is_paid"] for p in payments)
    assert client.get(f"/api/chits/{chit_id}").json()["status"] == "draft"


def test_start_is_refused_until_every_joined_member_has_paid(client, test_db):
    chit_id = create_draft(client)
    add_members(client, chit_id, 2)
    first = month_one(client, chit_id)[0]
    client.patch(f"/api/chits/{chit_id}/payments/{first['id']}/mark-paid")

    blocked = client.post(f"/api/chits/{chit_id}/start")
    assert blocked.status_code == 409
    assert "Still unpaid" in blocked.json()["detail"]
    test_db.expire_all()
    assert test_db.query(ChitFund).filter(ChitFund.id == chit_id).one().status == ChitStatus.DRAFT


def test_start_shrinks_the_chit_to_the_joined_members(client, test_db):
    chit_id = create_draft(client, total_members=5)
    add_members(client, chit_id, 3)
    mark_all_paid(client, chit_id)

    response = client.post(f"/api/chits/{chit_id}/start")
    assert response.status_code == 200
    chit = response.json()
    assert chit["status"] == "active"
    assert chit["current_month"] == 1
    assert chit["total_members"] == 4
    assert chit["duration_months"] == 4

    # The month 1 payments carry over, so the first draw can go ahead.
    payments = month_one(client, chit_id)
    assert len(payments) == 4 and all(p["is_paid"] for p in payments)
    draw = client.post(f"/api/chits/{chit_id}/draw", json={"expected_month": 1})
    assert draw.status_code == 200
    assert draw.json()["pot_amount"] == 40000

    # No more members can be added once it has started.
    late = client.post(f"/api/chits/{chit_id}/members", json={
        "name": "Late", "email": "late@example.com", "country": "IN",
    })
    assert late.status_code == 400


def test_start_needs_at_least_two_members(client, test_db):
    chit_id = create_draft(client)
    mark_all_paid(client, chit_id)
    response = client.post(f"/api/chits/{chit_id}/start")
    assert response.status_code == 409
    assert "at least 2" in response.json()["detail"]


def test_only_the_organizer_can_start(client, test_db):
    chit_id = create_draft(client)
    add_members(client, chit_id, 1)
    mark_all_paid(client, chit_id)
    member = test_db.query(Member).filter(
        Member.chit_fund_id == chit_id, Member.email == "member1@example.com"
    ).one()
    member.user_id = "member-1"
    test_db.commit()

    as_user("member-1")
    assert client.post(f"/api/chits/{chit_id}/start").status_code == 403
    as_user("organizer-1")


def test_starting_twice_is_refused(client, test_db):
    chit_id = create_draft(client)
    add_members(client, chit_id, 1)
    mark_all_paid(client, chit_id)
    assert client.post(f"/api/chits/{chit_id}/start").status_code == 200
    again = client.post(f"/api/chits/{chit_id}/start")
    assert again.status_code == 409


def test_auto_start_keeps_payments_marked_on_the_draft(client, test_db):
    chit_id = create_draft(client, total_members=3)
    add_members(client, chit_id, 1)
    mark_all_paid(client, chit_id)
    response = client.post(f"/api/chits/{chit_id}/members", json={
        "name": "Last", "email": "last@example.com", "country": "IN",
    })
    assert response.status_code == 200

    chit = client.get(f"/api/chits/{chit_id}").json()
    assert chit["status"] == "active"
    assert chit["total_members"] == 3
    payments = month_one(client, chit_id)
    assert len(payments) == 3
    assert sum(p["is_paid"] for p in payments) == 2


def test_removing_a_draft_member_removes_their_payment(client, test_db):
    chit_id = create_draft(client)
    add_members(client, chit_id, 2)
    member = test_db.query(Member).filter(
        Member.chit_fund_id == chit_id, Member.email == "member2@example.com"
    ).one()
    member_id = member.id
    assert client.delete(f"/api/chits/{chit_id}/members/{member_id}").status_code == 200
    test_db.expire_all()
    assert test_db.query(Payment).filter(Payment.member_id == member_id).count() == 0
    assert len(month_one(client, chit_id)) == 2


def test_deleting_a_draft_with_payments_works(client, test_db):
    chit_id = create_draft(client)
    add_members(client, chit_id, 1)
    mark_all_paid(client, chit_id)
    assert client.delete(f"/api/chits/{chit_id}").status_code == 200
    test_db.expire_all()
    assert test_db.query(Payment).filter(Payment.chit_fund_id == chit_id).count() == 0
