from fastapi import FastAPI, HTTPException, Depends, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
from sqlalchemy import or_, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.sql import func
from typing import List
import logging
import random
import time
import uuid
from datetime import datetime, timedelta, timezone

from database import get_db, engine, Base
from models import ChitFund, Member, DrawResult, Payment, ChitStatus
from schemas import (
    ChitFundCreate, ChitFundResponse, ChitFundListResponse,
    MemberCreate, MemberResponse, MembershipClaimResponse, PublicInviteResponse,
    DrawRequest, DrawResultResponse, PaymentResponse
)
from config import get_settings
from auth import get_current_user_id, get_current_user_email
from authz import get_chit_for_user, require_chit_organizer

app = FastAPI(
    title="ChitFund API",
    description="Backend API for Digital Chit Fund Management",
    version="1.0.0"
)

settings = get_settings()
origins = [origin.strip() for origin in settings.cors_origins.split(",")]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def with_viewer(chit: ChitFund, user_id: str) -> ChitFund:
    """Attach who the caller is in this chit, for the response only.

    Member ids and the organizer id are row ids, not Supabase user ids, so the
    client cannot work this out by comparing ids itself.
    """
    chit.is_organizer = chit.user_id == user_id
    chit.my_member_id = next((m.id for m in chit.members if m.user_id == user_id), None)
    return chit


def open_month(chit: ChitFund):
    """The month whose contributions are being collected, or None.

    Month N's contributions are collected before month N's draw, so the open
    month is the chit's current month while it is active. A draft chit already
    collects month 1 from the members who have joined, so the organizer can
    start it early once they have all paid.
    """
    if chit.status == ChitStatus.DRAFT:
        return 1
    if chit.status != ChitStatus.ACTIVE:
        return None
    if not 1 <= (chit.current_month or 0) <= chit.duration_months:
        return None
    return chit.current_month


def add_missing_month_payments(chit: ChitFund, db: Session) -> bool:
    """Add an unpaid row for every member who has none for the open month.

    Returns True when rows were added. The caller commits.
    """
    month = open_month(chit)
    if month is None:
        return False
    db.flush()
    member_ids = [m_id for (m_id,) in db.query(Member.id).filter(Member.chit_fund_id == chit.id)]
    have = {
        m_id for (m_id,) in db.query(Payment.member_id).filter(
            Payment.chit_fund_id == chit.id,
            Payment.month == month,
        )
    }
    missing = [m_id for m_id in member_ids if m_id not in have]
    for member_id in missing:
        db.add(Payment(
            chit_fund_id=chit.id,
            member_id=member_id,
            month=month,
            amount=chit.monthly_amount,
            is_paid=False,
        ))
    return bool(missing)


def with_open_month_payments(chit: ChitFund, db: Session) -> ChitFund:
    """Make sure the open month has a payment row per member before reading.

    Chits that were drawn before payments moved ahead of the draw have no rows
    for their open month yet, so they are filled in the first time they are read.
    Two readers can race to add the same rows; the unique key keeps one set.
    """
    if add_missing_month_payments(chit, db):
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
        db.refresh(chit)
    return chit


@app.get("/")
def read_root():
    return {"message": "ChitFund API is running", "version": "1.0.0"}


@app.get("/health/db")
def health_db(db: Session = Depends(get_db)):
    """Run one real query so the keep-alive ping counts as database activity.

    Supabase's free plan pauses a project after a week without database
    activity. The keep-alive workflow calls this once a day; it also wakes the
    Render instance on the way. No auth and no data in the response.
    """
    try:
        db.execute(text("select 1"))
    except Exception:
        logging.getLogger(__name__).exception("database health check failed")
        return JSONResponse(status_code=503, content={"database": "unreachable"})
    return {"database": "ok"}


@app.get("/api/chits", response_model=List[ChitFundListResponse])
def get_chits(user_id: str = Depends(get_current_user_id), db: Session = Depends(get_db)):
    chits = db.query(ChitFund).filter(
        or_(
            ChitFund.user_id == user_id,
            ChitFund.id.in_(db.query(Member.chit_fund_id).filter(Member.user_id == user_id))
        )
    ).all()
    return [with_viewer(with_open_month_payments(chit, db), user_id) for chit in chits]


@app.get("/api/invites/{chit_id}", response_model=PublicInviteResponse)
def get_public_invite(chit_id: str, db: Session = Depends(get_db)):
    chit = db.query(ChitFund).filter(ChitFund.id == chit_id).first()
    if not chit:
        raise HTTPException(status_code=404, detail="Invite not found")
    organizer = db.query(Member).filter(
        Member.id == chit.organizer_id,
        Member.chit_fund_id == chit_id,
    ).first()
    member_count = db.query(Member.id).filter(Member.chit_fund_id == chit_id).count()
    return PublicInviteResponse(
        id=chit.id,
        name=chit.name,
        description=chit.description,
        monthly_amount=chit.monthly_amount,
        currency=chit.currency,
        total_members=chit.total_members,
        duration_months=chit.duration_months,
        member_count=member_count,
        organizer_name=organizer.name if organizer else None,
        organizer_wins_first=chit.organizer_wins_first,
        status=chit.status,
    )


@app.get("/api/chits/{chit_id}", response_model=ChitFundResponse)
def get_chit(chit_id: str, user_id: str = Depends(get_current_user_id), db: Session = Depends(get_db)):
    chit = with_open_month_payments(get_chit_for_user(chit_id, user_id, db), db)
    return with_viewer(chit, user_id)


@app.get("/api/memberships/pending", response_model=List[MembershipClaimResponse])
def get_pending_memberships(
    email: str = Depends(get_current_user_email),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(Member, ChitFund)
        .join(ChitFund, ChitFund.id == Member.chit_fund_id)
        .filter(func.lower(Member.email) == email, Member.user_id.is_(None))
        .all()
    )
    return [
        MembershipClaimResponse(
            member_id=member.id,
            chit_id=chit.id,
            chit_name=chit.name,
            member_name=member.name,
            email=member.email,
        )
        for member, chit in rows
    ]


@app.post("/api/memberships/{member_id}/claim", response_model=MembershipClaimResponse)
def claim_membership(
    member_id: str,
    user_id: str = Depends(get_current_user_id),
    email: str = Depends(get_current_user_email),
    db: Session = Depends(get_db),
):
    member = db.query(Member).filter(Member.id == member_id).with_for_update().first()
    if not member:
        raise HTTPException(status_code=404, detail="Membership not found")
    if member.user_id is not None:
        if member.user_id == user_id:
            raise HTTPException(status_code=409, detail="Membership already claimed")
        raise HTTPException(status_code=409, detail="Membership already claimed by another account")
    if member.email.strip().lower() != email:
        raise HTTPException(status_code=404, detail="Membership not found")

    chit = db.query(ChitFund).filter(ChitFund.id == member.chit_fund_id).first()
    if not chit:
        raise HTTPException(status_code=404, detail="Chit fund not found")

    member.user_id = user_id
    db.commit()
    return MembershipClaimResponse(
        member_id=member.id,
        chit_id=chit.id,
        chit_name=chit.name,
        member_name=member.name,
        email=member.email,
    )


@app.post("/api/chits", response_model=ChitFundResponse)
def create_chit(payload: ChitFundCreate, user_id: str = Depends(get_current_user_id), db: Session = Depends(get_db)):
    organizer_id = str(__import__('uuid').uuid4())[:15]

    chit = ChitFund(
        name=payload.name,
        description=payload.description,
        monthly_amount=payload.monthly_amount,
        currency=payload.currency,
        total_members=payload.total_members,
        duration_months=payload.duration_months,
        organizer_id=organizer_id,
        organizer_wins_first=payload.organizer_wins_first,
        organizer_upi=payload.organizer_upi,
        status=ChitStatus.DRAFT,
        current_month=0,
        user_id=user_id,
    )
    db.add(chit)
    db.flush()

    organizer = Member(
        id=organizer_id,
        chit_fund_id=chit.id,
        name=payload.organizer_name,
        email=payload.organizer_email,
        country=payload.organizer_country,
        has_won=False,
        user_id=user_id,
    )
    db.add(organizer)
    # The organizer pays month 1 too, so their row opens with the chit.
    add_missing_month_payments(chit, db)

    db.commit()
    db.refresh(chit)
    return with_viewer(chit, user_id)


@app.post("/api/chits/{chit_id}/members", response_model=MemberResponse)
def add_member(chit_id: str, payload: MemberCreate, user_id: str = Depends(get_current_user_id), db: Session = Depends(get_db)):
    require_chit_organizer(chit_id, user_id, db)

    chit = db.query(ChitFund).filter(ChitFund.id == chit_id).with_for_update().first()
    if not chit:
        raise HTTPException(status_code=404, detail="Chit fund not found")
    if chit.user_id != user_id:
        raise HTTPException(status_code=403, detail="Organizer only")
    if chit.status != ChitStatus.DRAFT:
        raise HTTPException(status_code=400, detail="Cannot add members to an active chit")
    if len(chit.members) >= chit.total_members:
        raise HTTPException(status_code=400, detail="Maximum members reached")

    normalized_email = payload.email.strip().lower()
    existing = db.query(Member).filter(
        Member.chit_fund_id == chit_id,
        func.lower(Member.email) == normalized_email,
    ).first()
    if existing:
        raise HTTPException(status_code=400, detail="Member with this email already exists")

    member = Member(
        chit_fund_id=chit_id,
        name=payload.name,
        email=normalized_email,
        phone=payload.phone,
        country=payload.country,
        has_won=False,
        user_id=None,
    )
    db.add(member)
    db.flush()

    if len(chit.members) + 1 >= chit.total_members:
        chit.status = ChitStatus.ACTIVE
        chit.current_month = 1
    # Month 1 contributions are collected before the first draw, from each
    # member as they join. Payments already marked on the draft carry over.
    add_missing_month_payments(chit, db)

    db.commit()
    db.refresh(member)
    return member


@app.post("/api/chits/{chit_id}/start", response_model=ChitFundResponse)
def start_chit(chit_id: str, user_id: str = Depends(get_current_user_id), db: Session = Depends(get_db)):
    """Start a draft chit with the members who have joined so far.

    Only the organizer can do this, and only once every joined member is
    marked paid for month 1. The chit shrinks to the joined members: one draw
    per member, so the duration and each month's pot shrink with it, and the
    remaining open places close.
    """
    require_chit_organizer(chit_id, user_id, db)
    chit = db.query(ChitFund).filter(ChitFund.id == chit_id).with_for_update().first()
    if not chit:
        raise HTTPException(status_code=404, detail="Chit fund not found")
    if chit.user_id != user_id:
        raise HTTPException(status_code=403, detail="Organizer only")
    if chit.status != ChitStatus.DRAFT:
        raise HTTPException(status_code=409, detail="This chit has already started")

    add_missing_month_payments(chit, db)
    db.flush()
    members = db.query(Member).filter(Member.chit_fund_id == chit.id).all()
    if len(members) < 2:
        raise HTTPException(status_code=409, detail="A chit needs at least 2 members to start")

    paid_ids = {
        m_id for (m_id,) in db.query(Payment.member_id).filter(
            Payment.chit_fund_id == chit.id,
            Payment.month == 1,
            Payment.is_paid.is_(True),
        )
    }
    unpaid = [m for m in members if m.id not in paid_ids]
    if unpaid:
        names = ", ".join(m.name for m in unpaid)
        raise HTTPException(
            status_code=409,
            detail=f"Every joined member must pay for month 1 before the chit starts. Still unpaid: {names}",
        )

    chit.total_members = len(members)
    chit.duration_months = len(members)
    chit.status = ChitStatus.ACTIVE
    chit.current_month = 1
    db.commit()
    db.refresh(chit)
    return with_viewer(chit, user_id)


@app.delete("/api/chits/{chit_id}/members/{member_id}")
def remove_member(chit_id: str, member_id: str, user_id: str = Depends(get_current_user_id), db: Session = Depends(get_db)):
    require_chit_organizer(chit_id, user_id, db)
    chit = db.query(ChitFund).filter(ChitFund.id == chit_id).with_for_update().first()
    if not chit:
        raise HTTPException(status_code=404, detail="Chit fund not found")
    if chit.user_id != user_id:
        raise HTTPException(status_code=403, detail="Organizer only")
    if chit.status != ChitStatus.DRAFT:
        raise HTTPException(status_code=400, detail="Cannot remove members from an active chit")
    if member_id == chit.organizer_id:
        raise HTTPException(status_code=400, detail="Cannot remove the organizer")

    member = db.query(Member).filter(Member.id == member_id, Member.chit_fund_id == chit_id).with_for_update().first()
    if not member:
        raise HTTPException(status_code=404, detail="Member not found")

    db.delete(member)
    db.commit()
    return {"message": "Member removed successfully"}


@app.delete("/api/chits/{chit_id}")
def delete_chit(chit_id: str, user_id: str = Depends(get_current_user_id), db: Session = Depends(get_db)):
    require_chit_organizer(chit_id, user_id, db)
    chit = db.query(ChitFund).filter(ChitFund.id == chit_id).with_for_update().first()
    if not chit:
        raise HTTPException(status_code=404, detail="Chit fund not found")
    if chit.user_id != user_id:
        raise HTTPException(status_code=403, detail="Organizer only")
    db.delete(chit)
    db.commit()
    return {"message": "Chit fund deleted successfully"}


@app.get("/api/chits/{chit_id}/eligible", response_model=List[MemberResponse])
def get_eligible_members(chit_id: str, user_id: str = Depends(get_current_user_id), db: Session = Depends(get_db)):
    chit = get_chit_for_user(chit_id, user_id, db)
    eligible = [m for m in chit.members if not m.has_won]
    if not chit.organizer_wins_first and chit.current_month < chit.duration_months:
        eligible = [m for m in eligible if m.id != chit.organizer_id]
    return eligible


@app.post("/api/chits/{chit_id}/draw", response_model=DrawResultResponse)
def conduct_draw(chit_id: str, payload: DrawRequest, user_id: str = Depends(get_current_user_id), db: Session = Depends(get_db)):
    chit = db.query(ChitFund).filter(ChitFund.id == chit_id).with_for_update().first()
    if not chit:
        raise HTTPException(status_code=404, detail="Chit fund not found")
    if chit.user_id != user_id:
        raise HTTPException(status_code=403, detail="Organizer only")
    if chit.status != ChitStatus.ACTIVE:
        raise HTTPException(status_code=400, detail="Chit is not active")
    if chit.current_month > chit.duration_months:
        raise HTTPException(status_code=400, detail="All draws completed")

    month = chit.current_month
    if payload.expected_month != month:
        raise HTTPException(
            status_code=409,
            detail=f"Draw month is stale; current month is {month}",
        )

    existing_draw = db.query(DrawResult.id).filter(
        DrawResult.chit_fund_id == chit_id,
        DrawResult.month == month,
    ).first()
    if existing_draw:
        raise HTTPException(
            status_code=409,
            detail=f"Draw already completed for month {month}",
        )

    # Enforce a strict 30 * 24-hour period between successful draws.
    # The previous draw timestamp is authoritative; the client clock is not.
    last_draw = (
        db.query(DrawResult)
        .filter(DrawResult.chit_fund_id == chit_id)
        .order_by(DrawResult.drawn_at.desc())
        .first()
    )
    if last_draw and last_draw.drawn_at:
        last_draw_at = last_draw.drawn_at
        if last_draw_at.tzinfo is None:
            last_draw_at = last_draw_at.replace(tzinfo=timezone.utc)

        next_draw_at = last_draw_at + timedelta(days=30)
        now = datetime.now(timezone.utc)
        if now < next_draw_at:
            raise HTTPException(
                status_code=409,
                detail=(
                    "Draw is not yet eligible. "
                    f"The previous draw was completed at {last_draw_at.isoformat()}; "
                    f"the next draw is available at {next_draw_at.isoformat()}."
                ),
            )

    # Every member must have paid this month's contribution before its draw.
    # Rows are added here too, so a chit with missing rows cannot slip through.
    add_missing_month_payments(chit, db)
    db.flush()
    members = db.query(Member).filter(Member.chit_fund_id == chit_id).with_for_update().all()
    paid_rows = db.query(Payment.member_id, Payment.amount).filter(
        Payment.chit_fund_id == chit_id,
        Payment.month == month,
        Payment.is_paid.is_(True),
    ).all()
    paid_ids = {m_id for (m_id, _) in paid_rows}
    unpaid = [m for m in members if m.id not in paid_ids]
    if unpaid and not payload.allow_unpaid:
        names = ", ".join(m.name for m in unpaid)
        raise HTTPException(
            status_code=409,
            detail=f"Every member must pay for month {month} before the draw. Still unpaid: {names}",
        )
    if not paid_rows:
        raise HTTPException(
            status_code=409,
            detail=f"Nobody has paid for month {month} yet, so there is no pot to draw.",
        )
    # The pot is only what was actually paid, worked out here and never
    # taken from the client.
    pot_amount = sum(amount for (_, amount) in paid_rows)
    if payload.expected_pot is not None and payload.expected_pot != pot_amount:
        raise HTTPException(
            status_code=409,
            detail=(
                f"Payments changed since you looked: the pot for month {month} "
                f"is now {pot_amount}. Please check and try again."
            ),
        )

    eligible = [m for m in members if not m.has_won]
    if not eligible:
        raise HTTPException(status_code=400, detail="No eligible members")

    organizer = next((m for m in members if m.id == chit.organizer_id), None)
    is_first_month = month == 1
    is_last_month = month == chit.duration_months
    winner = None

    if chit.organizer_wins_first and is_first_month and organizer and not organizer.has_won:
        winner = organizer
    elif not chit.organizer_wins_first and is_last_month and organizer and not organizer.has_won:
        winner = organizer
    elif not chit.organizer_wins_first and len(eligible) == 1:
        winner = eligible[0]
    else:
        pool = eligible
        if not chit.organizer_wins_first and organizer and not organizer.has_won:
            pool = [m for m in eligible if m.id != chit.organizer_id]
        winner = random.choice(pool) if pool else random.choice(eligible)

    winner.has_won = True
    winner.won_in_month = month

    draw_result = DrawResult(
        chit_fund_id=chit.id,
        month=chit.current_month,
        winner_id=winner.id,
        winner_name=winner.name,
        pot_amount=pot_amount,
        paid_count=len(paid_rows),
        drawn_with_unpaid=bool(unpaid),
    )
    db.add(draw_result)

    chit.current_month += 1
    if chit.current_month > chit.duration_months:
        chit.status = ChitStatus.COMPLETED
    else:
        # Open the next month's contributions straight away.
        add_missing_month_payments(chit, db)

    db.commit()
    db.refresh(draw_result)
    return draw_result


@app.get("/api/chits/{chit_id}/payments", response_model=List[PaymentResponse])
def get_payments(chit_id: str, user_id: str = Depends(get_current_user_id), db: Session = Depends(get_db)):
    chit = with_open_month_payments(get_chit_for_user(chit_id, user_id, db), db)
    return chit.payments


@app.patch("/api/chits/{chit_id}/payments/{payment_id}/mark-paid")
def mark_paid(chit_id: str, payment_id: str, user_id: str = Depends(get_current_user_id), db: Session = Depends(get_db)):
    # Only the organizer confirms money arrived. Members pay (for example by
    # UPI) and the organizer marks it, so nobody can mark themselves paid.
    require_chit_organizer(chit_id, user_id, db)
    payment = db.query(Payment).filter(Payment.id == payment_id, Payment.chit_fund_id == chit_id).with_for_update().first()
    if not payment:
        raise HTTPException(status_code=404, detail="Payment not found")
    payment.is_paid = True
    payment.paid_at = func.now()
    payment.marked_by = "organizer"
    db.commit()
    db.refresh(payment)
    return payment


@app.patch("/api/chits/{chit_id}/payments/{payment_id}/mark-unpaid")
def mark_unpaid(chit_id: str, payment_id: str, user_id: str = Depends(get_current_user_id), db: Session = Depends(get_db)):
    require_chit_organizer(chit_id, user_id, db)
    payment = db.query(Payment).filter(Payment.id == payment_id, Payment.chit_fund_id == chit_id).with_for_update().first()
    if not payment:
        raise HTTPException(status_code=404, detail="Payment not found")
    payment.is_paid = False
    payment.paid_at = None
    payment.marked_by = None
    db.commit()
    db.refresh(payment)
    return payment


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
