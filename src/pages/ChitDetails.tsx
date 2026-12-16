import { useState, useEffect, useCallback } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import { ArrowLeft, Plus, PlayCircle, Users, Calendar, Crown, Info, Share2 } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert';
import {
  AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent,
  AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle,
} from '@/components/ui/alert-dialog';
import { Header } from '@/components/Header';
import { MembersList } from '@/components/MembersList';
import { DrawHistory } from '@/components/DrawHistory';
import { AddMemberDialog } from '@/components/AddMemberDialog';
import { DrawDialog } from '@/components/DrawDialog';
import { api } from '@/lib/api';
import { toast } from '@/hooks/use-toast';
import { ChitFund, Payment } from '@/types/chit';
import { format } from 'date-fns';

interface PaymentsTabProps {
  chit: ChitFund;
  month: number | null;
  payments: Payment[];
  onChange: () => Promise<void>;
}

function PaymentsTab({ chit, month, payments, onChange }: PaymentsTabProps) {
  // Member ids are not login ids, so the server tells us who we are in this chit.
  // Only the organizer confirms payments; the server enforces this too.
  const isOrganizer = chit.isOrganizer;
  const monthPayments = month === null ? [] : payments.filter(p => p.month === month);
  const paidCount = monthPayments.filter(p => p.is_paid).length;
  // UPI only moves rupees, so it is offered for INR chits only.
  const canPayByUpi = !!chit.organizerUpi && chit.currency.toUpperCase() === 'INR';

  const handlePayUPI = () => {
    const upiUrl = `upi://pay?pa=${chit.organizerUpi}&pn=Kuri&am=${chit.monthlyAmount}&cu=INR&tn=Kuri+Month+${month}`;
    window.location.href = upiUrl;
  };

  const handleMarkPaid = async (paymentId: string) => {
    try {
      await api.markPaid(chit.id, paymentId);
      await onChange();
    } catch (error: unknown) {
      const message = error instanceof Error ? error.message : 'Please try again.';
      toast({ title: 'Failed to mark paid', description: message, variant: 'destructive' });
    }
  };

  const handleMarkUnpaid = async (paymentId: string) => {
    try {
      await api.markUnpaid(chit.id, paymentId);
      await onChange();
    } catch (error: unknown) {
      const message = error instanceof Error ? error.message : 'Please try again.';
      toast({ title: 'Failed to mark unpaid', description: message, variant: 'destructive' });
    }
  };

  if (monthPayments.length === 0) {
    return <p className="text-muted-foreground text-sm">No payments for this month yet.</p>;
  }

  return (
    <div className="space-y-4">
      <p className="text-sm text-muted-foreground">
        Month {month}: {paidCount} of {monthPayments.length} paid.
        {chit.status === 'active' && ' Every member must pay before this month\'s draw.'}
        {chit.status === 'draft' && isOrganizer &&
          ' Once everyone who has joined is marked paid, you can start the chit without waiting for the rest.'}
        {!isOrganizer && ' The organizer marks payments once the money arrives.'}
      </p>
      {monthPayments.map(payment => {
        const member = chit.members.find(m => m.id === payment.member_id);
        const isOwnPayment = !!chit.myMemberId && payment.member_id === chit.myMemberId;

        return (
          <div key={payment.id} className="flex items-center justify-between rounded-lg border p-4">
            <div>
              <p className="font-medium">{member?.name}</p>
              <p className="text-sm text-muted-foreground">
                {chit.currency} {payment.amount} — Month {payment.month}
              </p>
            </div>
            <div className="flex items-center gap-2">
              {payment.is_paid ? (
                <>
                  <span className="text-green-600 text-sm font-medium">✓ Paid</span>
                  {isOrganizer && (
                    <Button size="sm" variant="ghost" onClick={() => handleMarkUnpaid(payment.id)}>
                      Undo
                    </Button>
                  )}
                </>
              ) : (
                <>
                  {isOrganizer ? (
                    <Button size="sm" variant="outline" onClick={() => handleMarkPaid(payment.id)}>
                      Mark as Paid
                    </Button>
                  ) : isOwnPayment && canPayByUpi ? (
                    <Button size="sm" onClick={handlePayUPI}>
                      Pay via UPI
                    </Button>
                  ) : (
                    <span className="text-sm text-muted-foreground">Unpaid</span>
                  )}
                </>
              )}
            </div>
          </div>
        );
      })}
    </div>
  );
}

export default function ChitDetails() {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const [chit, setChit] = useState<ChitFund | null>(null);
  const [payments, setPayments] = useState<Payment[]>([]);
  const [loading, setLoading] = useState(true);
  const [addMemberOpen, setAddMemberOpen] = useState(false);
  const [drawDialogOpen, setDrawDialogOpen] = useState(false);
  const [drawingAnyway, setDrawingAnyway] = useState(false);
  const [startConfirmOpen, setStartConfirmOpen] = useState(false);
  const [starting, setStarting] = useState(false);
  const [now, setNow] = useState(() => Date.now());

  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, []);

  const loadChit = useCallback(async () => {
    if (!id) return;
    setLoading(true);
    try {
      const data = await api.getChit(id);
      setChit(data);
    } catch (error: unknown) {
      console.error('Failed to load chit:', error);
      const message = error instanceof Error ? error.message : 'Please refresh the page.';
      toast({
        title: 'Failed to load chit',
        description: message,
        variant: 'destructive',
      });
    } finally {
      setLoading(false);
    }
  }, [id]);

  const loadPayments = useCallback(async () => {
    if (!id) return;
    try {
      setPayments(await api.getPayments(id));
    } catch (error: unknown) {
      console.error('Failed to load payments:', error);
    }
  }, [id]);

  useEffect(() => {
    loadChit();
    loadPayments();
  }, [loadChit, loadPayments]);

  if (loading) {
    return (
      <div className="min-h-screen bg-background">
        <Header />
        <main className="container py-8">
          <div className="animate-pulse space-y-6">
            <div className="h-8 bg-muted rounded w-1/4" />
            <div className="h-48 bg-muted rounded" />
          </div>
        </main>
      </div>
    );
  }

  if (!chit) {
    return (
      <div className="min-h-screen bg-background">
        <Header />
        <main className="container py-8">
          <Card className="max-w-md mx-auto text-center py-12">
            <CardHeader>
              <CardTitle>Chit/Kuri Not Found</CardTitle>
              <CardDescription>
                The chit fund/kuri you're looking for doesn't exist.
              </CardDescription>
            </CardHeader>
            <CardContent>
              <Button onClick={() => navigate('/')}>
                <ArrowLeft className="mr-2 h-4 w-4" />
                Back to Dashboard
              </Button>
            </CardContent>
          </Card>
        </main>
      </div>
    );
  }

  const getCurrencySymbol = (code: string): string => {
    const symbols: Record<string, string> = {
      INR: '₹', USD: '$', GBP: '£', EUR: '€',
      AED: 'د.إ', SGD: 'S$', AUD: 'A$', CAD: 'C$',
    };
    return symbols[code] || code;
  };

  const getStatusColor = (status: string): string => {
    switch (status) {
      case 'draft': return 'bg-yellow-500/10 text-yellow-500 border-yellow-500/20';
      case 'active': return 'bg-green-500/10 text-green-500 border-green-500/20';
      case 'completed': return 'bg-muted text-muted-foreground border-muted';
      default: return '';
    }
  };

  const organizer = chit.members.find(m => m.id === chit.organizerId);
  const totalValue = chit.monthlyAmount * chit.totalMembers;
  const canAddMembers = chit.status === 'draft' && chit.members.length < chit.totalMembers;
  const nextDrawAt = chit.nextDrawAt ? new Date(chit.nextDrawAt).getTime() : null;
  const lastDrawAt = chit.draws.length > 0
    ? Math.max(...chit.draws.map(draw => new Date(draw.drawnAt).getTime()))
    : null;
  const drawEligible = nextDrawAt === null || now >= nextDrawAt;
  // Month N is collected before month N's draw; a finished chit shows its last month.
  // A draft collects month 1 from members as they join.
  const paymentMonth =
    chit.status === 'active' ? chit.currentMonth
    : chit.status === 'completed' ? chit.durationMonths
    : 1;
  const paidPayments = payments.filter(p => p.month === paymentMonth && p.is_paid);
  const paidMemberIds = new Set(paidPayments.map(p => p.member_id));
  const unpaidMembers = chit.members.filter(m => !paidMemberIds.has(m.id));
  const allPaid = unpaidMembers.length === 0;
  // If the organizer draws before everyone pays, the pot is only what was paid.
  // The server works this out too and refuses the draw if it no longer matches.
  const paidPot = paidPayments.reduce((sum, p) => sum + p.amount, 0);
  const drawOpen =
    chit.isOrganizer &&
    chit.status === 'active' &&
    (chit.currentMonth ?? 0) <= chit.durationMonths &&
    drawEligible;
  const canDraw = drawOpen && allPaid;
  const canDrawAnyway = drawOpen && !allPaid && paidPayments.length > 0;
  const membersNeeded = chit.totalMembers - chit.members.length;
  // The organizer can start a draft early with the members who have joined,
  // once each of them is marked paid for month 1. The server checks this too.
  const canStartEarly =
    chit.isOrganizer &&
    chit.status === 'draft' &&
    chit.members.length >= 2 &&
    membersNeeded > 0 &&
    allPaid;
  const earlyPot = chit.monthlyAmount * chit.members.length;

  const handleStart = async () => {
    setStarting(true);
    try {
      await api.startChit(chit.id);
      toast({ title: 'Chit started', description: `${chit.members.length} members, month 1 is open for the draw.` });
      setStartConfirmOpen(false);
      await loadChit();
      await loadPayments();
    } catch (error: unknown) {
      const message = error instanceof Error ? error.message : 'Please try again.';
      toast({ title: 'Could not start the chit', description: message, variant: 'destructive' });
    } finally {
      setStarting(false);
    }
  };

  return (
    <div className="min-h-screen bg-background">
      <Header />

      <main className="container py-8">
        <Button variant="ghost" className="mb-6" onClick={() => navigate('/')}>
          <ArrowLeft className="mr-2 h-4 w-4" />
          Back to Dashboard
        </Button>

        <div className="flex flex-col lg:flex-row lg:items-start lg:justify-between gap-6 mb-8">
          <div>
            <div className="flex items-center gap-3 mb-2">
              <h1 className="text-3xl font-bold">{chit.name}</h1>
              <Badge variant="outline" className={getStatusColor(chit.status)}>
                {chit.status.charAt(0).toUpperCase() + chit.status.slice(1)}
              </Badge>
            </div>
            {chit.description && (
              <p className="text-muted-foreground mb-4">{chit.description}</p>
            )}
            <div className="flex flex-wrap items-center gap-4 text-sm text-muted-foreground">
              <span className="flex items-center gap-1">
                <Crown className="h-4 w-4" />
                Organized by {organizer?.name}
              </span>
              <span className="flex items-center gap-1">
                <Calendar className="h-4 w-4" />
                Created {format(new Date(chit.createdAt), 'PP')}
              </span>
            </div>
          </div>

          <div className="flex gap-3">
            {canAddMembers && (
              <>
                <Button variant="outline" onClick={() => {
                  const link = `${window.location.origin}/join/${chit.id}`;
                  navigator.clipboard.writeText(link).then(() => {
                    toast({ title: 'Invite link copied!', description: 'Share this link with members to join.' });
                  }).catch(() => {
                    toast({ title: 'Copy failed', variant: 'destructive' });
                  });
                }}>
                  <Share2 className="mr-2 h-4 w-4" />
                  Copy Invite Link
                </Button>
                <Button variant="outline" onClick={() => setAddMemberOpen(true)}>
                  <Plus className="mr-2 h-4 w-4" />
                  Add Member
                </Button>
              </>
            )}
            {canStartEarly && (
              <Button onClick={() => setStartConfirmOpen(true)}>
                <PlayCircle className="mr-2 h-4 w-4" />
                Start chit
              </Button>
            )}
            {drawOpen && (
              <Button
                onClick={() => {
                  setDrawingAnyway(false);
                  setDrawDialogOpen(true);
                }}
                disabled={!canDraw}
                title={canDraw ? undefined : 'Every member must be marked paid first'}
              >
                <PlayCircle className="mr-2 h-4 w-4" />
                Conduct Draw
              </Button>
            )}
            {chit.status === 'active' && !drawEligible && nextDrawAt !== null && (
              <div className="rounded-lg border bg-muted/40 px-4 py-2 text-sm text-muted-foreground">
                <div className="font-medium text-foreground">Next draw available</div>
                <div>{format(new Date(nextDrawAt), 'PPp')}</div>
              </div>
            )}
          </div>
        </div>

        {chit.status === 'draft' && membersNeeded > 0 && (
          <Alert className="mb-6">
            <Info className="h-4 w-4" />
            <AlertTitle>Waiting for Members</AlertTitle>
            <AlertDescription>
              {membersNeeded} more member{membersNeeded > 1 ? 's' : ''} needed to start the chit.
              Once all {chit.totalMembers} members join, the chit will automatically become active.
              {chit.isOrganizer && (canStartEarly
                ? ' Everyone who has joined is paid for month 1, so you can start now with them.'
                : ' To start sooner, mark everyone who has joined as paid in the Payments tab, then use Start chit.')}
            </AlertDescription>
          </Alert>
        )}

        {chit.status === 'active' && nextDrawAt !== null && !drawEligible && (
          <Alert className="mb-6">
            <Calendar className="h-4 w-4" />
            <AlertTitle>Draw waiting period</AlertTitle>
            <AlertDescription>
              The previous draw was completed on {format(new Date(lastDrawAt!), 'PPp')}.
              The next draw becomes available after the strict 30-day waiting period,
              on {format(new Date(nextDrawAt), 'PPp')}.
            </AlertDescription>
          </Alert>
        )}

        {drawOpen && !allPaid && (
          <Alert className="mb-6">
            <Info className="h-4 w-4" />
            <AlertTitle>Waiting on month {paymentMonth} payments</AlertTitle>
            <AlertDescription>
              <p>
                The draw opens once every member is marked paid. Still unpaid:{' '}
                {unpaidMembers.map(m => m.name).join(', ')}.
              </p>
              {canDrawAnyway && (
                <div className="mt-3 flex flex-wrap items-center gap-3">
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() => {
                      setDrawingAnyway(true);
                      setDrawDialogOpen(true);
                    }}
                  >
                    Draw anyway
                  </Button>
                  <span className="text-sm text-muted-foreground">
                    The pot would be {getCurrencySymbol(chit.currency)}{paidPot.toLocaleString()}
                    {' '}({paidPayments.length} of {chit.members.length} paid) instead
                    of {getCurrencySymbol(chit.currency)}{totalValue.toLocaleString()}.
                  </span>
                </div>
              )}
            </AlertDescription>
          </Alert>
        )}

        <div className="grid grid-cols-2 md:grid-cols-4 gap-4 mb-8">
          <Card>
            <CardContent className="pt-6">
              <p className="text-sm text-muted-foreground">Monthly Contribution</p>
              <p className="text-2xl font-bold">
                {getCurrencySymbol(chit.currency)}{chit.monthlyAmount.toLocaleString()}
              </p>
            </CardContent>
          </Card>
          <Card>
            <CardContent className="pt-6">
              <p className="text-sm text-muted-foreground">Total Pot</p>
              <p className="text-2xl font-bold text-primary">
                {getCurrencySymbol(chit.currency)}{totalValue.toLocaleString()}
              </p>
            </CardContent>
          </Card>
          <Card>
            <CardContent className="pt-6">
              <p className="text-sm text-muted-foreground">Members</p>
              <p className="text-2xl font-bold">
                {chit.members.length}/{chit.totalMembers}
              </p>
            </CardContent>
          </Card>
          <Card>
            <CardContent className="pt-6">
              <p className="text-sm text-muted-foreground">
                {chit.status === 'active' ? 'Current Month' : 'Duration'}
              </p>
              <p className="text-2xl font-bold">
                {chit.status === 'active'
                  ? `${chit.currentMonth}/${chit.durationMonths}`
                  : `${chit.durationMonths} months`}
              </p>
            </CardContent>
          </Card>
        </div>

        <Card className="mb-6 border-primary/20 bg-primary/5">
          <CardContent className="pt-6">
            <div className="flex items-start gap-3">
              <Crown className="h-5 w-5 text-primary mt-0.5" />
              <div>
                <p className="font-medium">Organizer Win Rule</p>
                <p className="text-sm text-muted-foreground">
                  {chit.organizerWinsFirst
                    ? `${organizer?.name} (organizer) will receive the chit in the first month`
                    : `${organizer?.name} (organizer) will receive the chit in the last month`}
                </p>
              </div>
            </div>
          </CardContent>
        </Card>

        <Tabs defaultValue="members" className="space-y-6">
          <TabsList>
            <TabsTrigger value="members" className="gap-2">
              <Users className="h-4 w-4" />
              Members ({chit.members.length})
            </TabsTrigger>
            <TabsTrigger value="payments">
              Payments
            </TabsTrigger>
            <TabsTrigger value="history" className="gap-2">
              History ({chit.draws.length})
            </TabsTrigger>
          </TabsList>

          <TabsContent value="members">
            <MembersList
              chit={chit}
              onUpdate={() => {
                loadChit();
                loadPayments();
              }}
            />
          </TabsContent>

          <TabsContent value="payments">
            <PaymentsTab
              chit={chit}
              month={paymentMonth}
              payments={payments}
              onChange={loadPayments}
            />
          </TabsContent>

          <TabsContent value="history">
            <DrawHistory chit={chit} />
          </TabsContent>
        </Tabs>
      </main>

      <AlertDialog open={startConfirmOpen} onOpenChange={setStartConfirmOpen}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Start with {chit.members.length} members?</AlertDialogTitle>
            <AlertDialogDescription>
              The chit becomes {chit.members.length} members over {chit.members.length} months instead
              of {chit.totalMembers}. Each month's pot becomes {getCurrencySymbol(chit.currency)}
              {earlyPot.toLocaleString()} instead of {getCurrencySymbol(chit.currency)}
              {totalValue.toLocaleString()}. The {membersNeeded} open place{membersNeeded > 1 ? 's' : ''} close,
              so nobody else can join. Month 1 payments already marked stay paid.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel disabled={starting}>Cancel</AlertDialogCancel>
            <AlertDialogAction
              disabled={starting}
              onClick={(event) => {
                event.preventDefault();
                handleStart();
              }}
            >
              {starting ? 'Starting…' : 'Start chit'}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>

      <AddMemberDialog
        open={addMemberOpen}
        onOpenChange={setAddMemberOpen}
        chitId={chit.id}
        onSuccess={() => {
          loadChit();
          loadPayments();
        }}
      />

      <DrawDialog
        open={drawDialogOpen}
        onOpenChange={setDrawDialogOpen}
        chit={chit}
        drawAnyway={drawingAnyway ? {
          pot: paidPot,
          paidCount: paidPayments.length,
          unpaidNames: unpaidMembers.map(m => m.name),
        } : undefined}
        onSuccess={() => {
          loadChit();
          loadPayments();
        }}
      />
    </div>
  );
}