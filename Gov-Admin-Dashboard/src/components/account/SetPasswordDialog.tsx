import { FormEvent, useEffect, useState } from 'react';
import { KeyRound, Loader2 } from 'lucide-react';
import { toast } from 'sonner';
import { Button } from '@/components/ui/button';
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { changePassword } from '@/lib/adminApi';
import type { AuthenticatedUser } from '@/lib/api';

interface Props {
  user: AuthenticatedUser;
  open: boolean;
  // required: a password someone else made (new panchayat login or a reset); it cannot be closed until changed
  required?: boolean;
  onClose: () => void;
  onChanged: () => void;
}

// New password, and for a new Gram Panchayat login also the officer's name and mobile (both optional).
export function SetPasswordDialog({ user, open, required = false, onClose, onChanged }: Props) {
  const [form, setForm] = useState({ old: '', next: '', again: '', first: '', last: '', phone: '' });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const askDetails = required && !user.phone_number;

  useEffect(() => {
    if (open) {
      setForm({ old: '', next: '', again: '', first: '', last: '', phone: '' });
      setError('');
    }
  }, [open]);

  const set = (key: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement>) => setForm((f) => ({ ...f, [key]: e.target.value }));

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (form.next !== form.again) {
      setError('The two new passwords are not the same.');
      return;
    }
    setBusy(true);
    setError('');
    try {
      await changePassword({
        old_password: form.old, new_password: form.next,
        ...(askDetails ? { first_name: form.first.trim(), last_name: form.last.trim(), phone_number: form.phone.trim() } : {}),
      });
      toast.success('Password changed. Use the new one from now on.');
      onChanged();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={(o) => !o && !required && onClose()}>
      <DialogContent className="sm:max-w-md" onEscapeKeyDown={(e) => required && e.preventDefault()}
        onPointerDownOutside={(e) => required && e.preventDefault()} hideClose={required}>
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2"><KeyRound className="h-5 w-5 text-primary" />
            {required ? 'Set your own password' : 'Change password'}</DialogTitle>
          <DialogDescription>
            {required
              ? 'This login was made for you with a temporary password. Choose your own before you continue.'
              : 'At least 8 characters; not only numbers and not too close to your name.'}
          </DialogDescription>
        </DialogHeader>
        <form onSubmit={submit} className="space-y-4">
          <div className="space-y-1.5">
            <Label htmlFor="pw-old">{required ? 'Temporary password' : 'Current password'}</Label>
            <Input id="pw-old" type="password" autoComplete="current-password" value={form.old} onChange={set('old')} required />
          </div>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div className="space-y-1.5">
              <Label htmlFor="pw-new">New password</Label>
              <Input id="pw-new" type="password" autoComplete="new-password" value={form.next} onChange={set('next')} required minLength={8} />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="pw-again">New password again</Label>
              <Input id="pw-again" type="password" autoComplete="new-password" value={form.again} onChange={set('again')} required minLength={8} />
            </div>
          </div>
          {askDetails && (
            <div className="space-y-4 rounded-lg border bg-muted/30 p-3">
              <p className="text-xs text-muted-foreground">Optional: who uses this login, so citizens' complaints show a name and the district office can call.</p>
              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                <div className="space-y-1.5">
                  <Label htmlFor="pw-first">First name</Label>
                  <Input id="pw-first" autoComplete="given-name" value={form.first} onChange={set('first')} />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="pw-last">Last name</Label>
                  <Input id="pw-last" autoComplete="family-name" value={form.last} onChange={set('last')} />
                </div>
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="pw-phone">Mobile number</Label>
                <Input id="pw-phone" type="tel" inputMode="tel" autoComplete="tel" placeholder="10-digit mobile" value={form.phone} onChange={set('phone')} />
              </div>
            </div>
          )}
          {error && <p role="alert" className="rounded-md bg-destructive/10 px-3 py-2 text-sm text-destructive">{error}</p>}
          <DialogFooter className="gap-2">
            {!required && <Button type="button" variant="outline" onClick={onClose}>Cancel</Button>}
            <Button type="submit" disabled={busy}>
              {busy && <Loader2 className="mr-2 h-4 w-4 animate-spin" />} Save new password
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
