export interface Member {
  id: string;
  name: string;
  email: string;
  phone?: string;
  country: string;
  hasWon: boolean;
  wonInMonth?: number;
}

export interface PendingMembership {
  memberId: string;
  chitId: string;
  chitName: string;
  memberName: string;
  email: string;
}

export interface DrawResult {
  id: string;
  month: number;
  winnerId: string;
  winnerName: string;
  drawnAt: string;
  /** What the winner received. Missing for draws made before it was recorded. */
  potAmount?: number;
  paidCount?: number;
  /** True when the organizer drew before every member had paid. */
  drawnWithUnpaid: boolean;
}

export interface Payment {
  id: string;
  member_id: string;
  month: number;
  amount: number;
  is_paid: boolean;
  paid_at?: string;
  marked_by?: string;
}

export interface ChitFund {
  id: string;
  name: string;
  description?: string;
  monthlyAmount: number;
  currency: string;
  totalMembers: number;
  durationMonths: number;
  currentMonth: number;
  organizerId: string;
  organizerWinsFirst: boolean;
  organizerUpi?: string;
  members: Member[];
  draws: DrawResult[];
  nextDrawAt?: string;
  status: 'draft' | 'active' | 'completed';
  createdAt: string;
  /** True when the signed-in user organizes this chit (set by the server). */
  isOrganizer: boolean;
  /** The signed-in user's member id in this chit, if they are a member (set by the server). */
  myMemberId?: string;
}

export interface CreateChitPayload {
  name: string;
  description?: string;
  monthlyAmount: number;
  currency: string;
  totalMembers: number;
  organizerName: string;
  organizerEmail: string;
  organizerCountry: string;
  organizerWinsFirst: boolean;
  organizerUpi?: string;
}

export interface AddMemberPayload {
  name: string;
  email: string;
  phone?: string;
  country: string;
  upiEnabled?: boolean;
  upiId?: string;
}
