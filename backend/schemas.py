from pydantic import BaseModel, EmailStr, Field
from typing import Optional, List
from datetime import datetime
from enum import Enum


class ChitStatusEnum(str, Enum):
    draft = "draft"
    active = "active"
    completed = "completed"


class PaymentResponse(BaseModel):
    id: str
    member_id: str
    month: int
    amount: int
    is_paid: bool
    paid_at: Optional[datetime]
    marked_by: Optional[str]

    class Config:
        from_attributes = True


class MemberCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    email: EmailStr
    phone: Optional[str] = Field(default=None, max_length=20)
    country: str = Field(min_length=1, max_length=100)


class MemberResponse(BaseModel):
    id: str
    name: str
    email: str
    phone: Optional[str]
    country: str
    has_won: bool
    won_in_month: Optional[int]

    class Config:
        from_attributes = True


class PublicInviteResponse(BaseModel):
    id: str
    name: str
    description: Optional[str]
    monthly_amount: int
    currency: str
    total_members: int
    duration_months: int
    member_count: int
    organizer_name: Optional[str]
    organizer_wins_first: bool
    status: ChitStatusEnum


class MembershipClaimResponse(BaseModel):
    member_id: str
    chit_id: str
    chit_name: str
    member_name: str
    email: str


class DrawRequest(BaseModel):
    expected_month: int = Field(ge=1)
    # Organizer chose to draw although some members have not paid.
    allow_unpaid: bool = False
    # The pot the organizer was shown. If payments changed since, the draw
    # is refused so they never confirm one amount and pay out another.
    expected_pot: Optional[int] = Field(default=None, ge=0)


class DrawResultResponse(BaseModel):
    id: str
    month: int
    winner_id: str
    winner_name: str
    drawn_at: datetime
    pot_amount: Optional[int] = None
    paid_count: Optional[int] = None
    drawn_with_unpaid: bool = False

    class Config:
        from_attributes = True


class ChitFundCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    description: Optional[str] = Field(default=None, max_length=500)
    monthly_amount: int = Field(gt=0)
    currency: str = Field(default="INR", min_length=1, max_length=10)
    total_members: int = Field(ge=2, le=20)
    organizer_name: str = Field(min_length=1, max_length=100)
    organizer_email: EmailStr
    organizer_country: str = Field(min_length=1, max_length=100)
    organizer_wins_first: bool = True
    organizer_upi: Optional[str] = Field(default=None, max_length=100)

    @property
    def duration_months(self) -> int:
        """A Kuri has exactly one draw/month per member."""
        return self.total_members


class ChitFundResponse(BaseModel):
    id: str
    name: str
    description: Optional[str]
    monthly_amount: int
    currency: str
    total_members: int
    duration_months: int
    current_month: int
    organizer_id: str
    organizer_wins_first: bool
    organizer_upi: Optional[str]
    status: ChitStatusEnum
    created_at: datetime
    members: List[MemberResponse]
    draws: List[DrawResultResponse]
    payments: List[PaymentResponse]
    next_draw_at: Optional[datetime] = None
    # Viewer-specific fields: the member ids above are not Supabase user ids,
    # so the client needs the server to say who the caller is in this chit.
    is_organizer: bool = False
    my_member_id: Optional[str] = None

    class Config:
        from_attributes = True


class ChitFundListResponse(BaseModel):
    id: str
    name: str
    description: Optional[str]
    monthly_amount: int
    currency: str
    total_members: int
    duration_months: int
    current_month: int
    organizer_id: str
    organizer_wins_first: bool
    organizer_upi: Optional[str]
    status: ChitStatusEnum
    created_at: datetime
    members: List[MemberResponse]
    draws: List[DrawResultResponse]
    payments: List[PaymentResponse]
    is_organizer: bool = False
    my_member_id: Optional[str] = None
