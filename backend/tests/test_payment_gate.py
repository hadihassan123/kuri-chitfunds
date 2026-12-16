"""Payments are organizer-only and every member pays before a month's draw."""
from conftest import override_user
from auth import get_current_user_id
from main import app
from models import ChitFund, ChitStatus, DrawResult, Member, Payment
from test_draw_guard import pay_month, seed_active_kuri


def as_user(user_id: str):
    app.dependency_overrides[get_current_user_id] = override_user(user_id)


def month_payments(db, chit_id, month):
    return db.query(Payment).filter(
        Payment.chit_fund_id == chit_id,
        Payment.month == month,
    ).all()


def test_draw_is_refused_until_every_member_has_paid(client, test_db):
    chit_id = seed_active_kuri(test_db)
    client.get(f"/api/chits/{chit_id}")  # opens month 1 rows

    organizer_payment = next(
        p for p in month_payments(test_db, chit_id, 1) if p.member_id == "organizer-member"
    )
    assert client.patch(
        f"/api/chits/{chit_id}/payments/{organizer_payment.id}/mark-paid"
    ).status_code == 200

    blocked = client.post(f"/api/chits/{chit_id}/draw", json={"expected_month": 1})
    assert blocked.status_code == 409
    detail = blocked.json()["detail"]
    assert "Member 2" in detail
    assert "Organizer" not in detail.split("unpaid:")[1]

    test_db.expire_all()
    chit = test_db.query(ChitFund).filter(ChitFund.id == chit_id).one()
    assert chit.current_month == 1
    assert test_db.query(DrawResult).filter(DrawResult.chit_fund_id == chit_id).count() == 0

    pay_month(test_db, chit_id, 1)
    allowed = client.post(f"/api/chits/{chit_id}/draw", json={"expected_month": 1})
    assert allowed.status_code == 200


def test_draw_is_refused_when_open_month_has_no_payment_rows(client, test_db):
    # A chit drawn under the old flow has no rows for its open month yet.
    chit_id = seed_active_kuri(test_db)
    blocked = client.post(f"/api/chits/{chit_id}/draw", json={"expected_month": 1})
    assert blocked.status_code == 409
    assert "Member 2" in blocked.json()["detail"]


def test_reading_a_chit_fills_in_missing_open_month_rows(client, test_db):
    chit_id = seed_active_kuri(test_db)
    assert month_payments(test_db, chit_id, 1) == []

    as_user("member-2")
    response = client.get(f"/api/chits/{chit_id}")
    assert response.status_code == 200
    assert {p["month"] for p in response.json()["payments"]} == {1}
    assert len(response.json()["payments"]) == 2

    # Reading again does not add duplicates.
    again = client.get(f"/api/chits/{chit_id}/payments")
    assert len(again.json()) == 2


def test_member_cannot_mark_any_payment_paid(client, test_db):
    chit_id = seed_active_kuri(test_db)
    client.get(f"/api/chits/{chit_id}")
    as_user("member-2")
    for payment in month_payments(test_db, chit_id, 1):
        response = client.patch(f"/api/chits/{chit_id}/payments/{payment.id}/mark-paid")
        assert response.status_code == 403
    test_db.expire_all()
    assert not any(p.is_paid for p in month_payments(test_db, chit_id, 1))


def test_completed_chit_opens_no_new_month(client, test_db):
    chit_id = seed_active_kuri(test_db)
    chit = test_db.query(ChitFund).filter(ChitFund.id == chit_id).one()
    chit.current_month = 2
    test_db.commit()
    pay_month(test_db, chit_id, 2)

    response = client.post(f"/api/chits/{chit_id}/draw", json={"expected_month": 2})
    assert response.status_code == 200

    test_db.expire_all()
    chit = test_db.query(ChitFund).filter(ChitFund.id == chit_id).one()
    assert chit.status == ChitStatus.COMPLETED
    assert month_payments(test_db, chit_id, 3) == []


def test_organizer_can_draw_anyway_and_pot_is_only_what_was_paid(client, test_db):
    chit_id = seed_active_kuri(test_db)
    client.get(f"/api/chits/{chit_id}")
    organizer_payment = next(
        p for p in month_payments(test_db, chit_id, 1) if p.member_id == "organizer-member"
    )
    client.patch(f"/api/chits/{chit_id}/payments/{organizer_payment.id}/mark-paid")

    # Without the organizer's say-so the draw is still refused.
    assert client.post(
        f"/api/chits/{chit_id}/draw", json={"expected_month": 1}
    ).status_code == 409

    response = client.post(
        f"/api/chits/{chit_id}/draw",
        json={"expected_month": 1, "allow_unpaid": True, "expected_pot": 1000},
    )
    assert response.status_code == 200
    draw = response.json()
    assert draw["pot_amount"] == 1000  # 1 of 2 members paid 1000
    assert draw["paid_count"] == 1
    assert draw["drawn_with_unpaid"] is True

    # The unpaid member's month 1 payment stays on record as unpaid.
    test_db.expire_all()
    unpaid = [p for p in month_payments(test_db, chit_id, 1) if not p.is_paid]
    assert [p.member_id for p in unpaid] == ["member-2"]

    listed = client.get(f"/api/chits/{chit_id}").json()["draws"]
    assert listed[0]["pot_amount"] == 1000


def test_full_draw_records_full_pot(client, test_db):
    chit_id = seed_active_kuri(test_db)
    pay_month(test_db, chit_id, 1)
    draw = client.post(f"/api/chits/{chit_id}/draw", json={"expected_month": 1}).json()
    assert draw["pot_amount"] == 2000
    assert draw["paid_count"] == 2
    assert draw["drawn_with_unpaid"] is False


def test_draw_anyway_refused_when_nobody_paid(client, test_db):
    chit_id = seed_active_kuri(test_db)
    response = client.post(
        f"/api/chits/{chit_id}/draw",
        json={"expected_month": 1, "allow_unpaid": True},
    )
    assert response.status_code == 409
    assert "Nobody has paid" in response.json()["detail"]


def test_draw_anyway_refused_when_pot_changed_since_preview(client, test_db):
    chit_id = seed_active_kuri(test_db)
    pay_month(test_db, chit_id, 1)  # both paid: pot is 2000
    response = client.post(
        f"/api/chits/{chit_id}/draw",
        json={"expected_month": 1, "allow_unpaid": True, "expected_pot": 1000},
    )
    assert response.status_code == 409
    assert "2000" in response.json()["detail"]
    test_db.expire_all()
    assert test_db.query(DrawResult).filter(DrawResult.chit_fund_id == chit_id).count() == 0


def test_member_cannot_draw_anyway(client, test_db):
    chit_id = seed_active_kuri(test_db)
    as_user("member-2")
    response = client.post(
        f"/api/chits/{chit_id}/draw",
        json={"expected_month": 1, "allow_unpaid": True},
    )
    assert response.status_code == 403
