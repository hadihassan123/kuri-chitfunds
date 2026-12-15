import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { Coins } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { supabase } from '@/lib/supabase';
import { useAuth } from '@/context/AuthContext';
import { useToast } from '@/hooks/use-toast';

const MIN_PASSWORD_LENGTH = 8;

export default function ResetPassword() {
  const navigate = useNavigate();
  const { toast } = useToast();
  // Supabase signs the user in from the link in the reset email, so a session
  // here means the link was valid.
  const { session, loading: authLoading } = useAuth();
  const [password, setPassword] = useState('');
  const [confirm, setConfirm] = useState('');
  const [saving, setSaving] = useState(false);

  const handleSubmit = async () => {
    if (password.length < MIN_PASSWORD_LENGTH) {
      toast({
        title: 'Password too short',
        description: `Use at least ${MIN_PASSWORD_LENGTH} characters.`,
        variant: 'destructive',
      });
      return;
    }
    if (password !== confirm) {
      toast({ title: "Passwords don't match", description: 'Please type the same password twice.', variant: 'destructive' });
      return;
    }

    setSaving(true);
    try {
      const { error } = await supabase!.auth.updateUser({ password });
      if (error) throw error;
      toast({ title: 'Password updated', description: 'You are now signed in.' });
      navigate('/');
    } catch (error: unknown) {
      const message = error instanceof Error ? error.message : 'Please try again.';
      toast({ title: 'Could not update password', description: message, variant: 'destructive' });
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="min-h-screen bg-background flex items-center justify-center px-4">
      <Card className="w-full max-w-md">
        <CardHeader className="text-center">
          <div className="mx-auto w-12 h-12 rounded-full bg-primary/10 flex items-center justify-center mb-3">
            <Coins className="h-6 w-6 text-primary" />
          </div>
          <CardTitle className="text-2xl">Choose a new password</CardTitle>
          {!authLoading && !session && (
            <CardDescription>This reset link is invalid or has expired.</CardDescription>
          )}
        </CardHeader>

        <CardContent className="space-y-4">
          {authLoading ? (
            <p className="text-center text-sm text-muted-foreground animate-pulse">Loading...</p>
          ) : session ? (
            <>
              <div className="space-y-2">
                <Label htmlFor="password">New password</Label>
                <Input
                  id="password"
                  type="password"
                  autoComplete="new-password"
                  value={password}
                  onChange={e => setPassword(e.target.value)}
                />
              </div>
              <div className="space-y-2">
                <Label htmlFor="confirm">Confirm new password</Label>
                <Input
                  id="confirm"
                  type="password"
                  autoComplete="new-password"
                  value={confirm}
                  onChange={e => setConfirm(e.target.value)}
                  onKeyDown={e => e.key === 'Enter' && handleSubmit()}
                />
              </div>
              <Button className="w-full" onClick={handleSubmit} disabled={saving}>
                {saving ? 'Saving...' : 'Update password'}
              </Button>
            </>
          ) : (
            <p className="text-center text-sm">
              <Link to="/forgot-password" className="text-primary hover:underline font-medium">
                Request a new reset link
              </Link>
            </p>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
