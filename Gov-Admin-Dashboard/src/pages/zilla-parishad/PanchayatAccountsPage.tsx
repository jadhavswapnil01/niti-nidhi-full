import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Check, Copy, KeyRound, Loader2, Plus, ShieldCheck, UserCog } from 'lucide-react';
import { toast } from 'sonner';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import {
  createPanchayatAccount, fetchPanchayatAccounts, NewPassword, PanchayatAccount, resetPanchayatPassword,
} from '@/lib/adminApi';

const when = (iso: string | null) => (iso
  ? new Date(iso).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })
  : 'Never');

// The password is shown once: the officer passes it to the panchayat, who must change it at the first sign-in.
function PasswordShown({ value, onClose }: { value: NewPassword | null; onClose: () => void }) {
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    if (!value) return;
    try {
      await navigator.clipboard.writeText(`Username: ${value.username}\nPassword: ${value.password}`);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      toast.error('Could not copy; select the text instead.');
    }
  };
  return (
    <Dialog open={!!value} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2"><ShieldCheck className="h-5 w-5 text-success" /> Login ready</DialogTitle>
          <DialogDescription>
            Give these to the Gram Panchayat{value?.village ? ` of ${value.village}` : ''}. The password is shown only now;
            the dashboard asks them to set their own at the first sign-in.
          </DialogDescription>
        </DialogHeader>
        {value && (
          <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-2 rounded-lg border bg-muted/40 p-4 font-mono text-sm">
            <dt className="text-muted-foreground">Username</dt><dd className="select-all break-all">{value.username}</dd>
            <dt className="text-muted-foreground">Password</dt><dd className="select-all break-all">{value.password}</dd>
          </dl>
        )}
        <DialogFooter className="gap-2">
          <Button variant="outline" onClick={copy}>{copied ? <Check className="mr-2 h-4 w-4" /> : <Copy className="mr-2 h-4 w-4" />} Copy both</Button>
          <Button onClick={onClose}>Done</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

export function PanchayatAccountsPage() {
  const qc = useQueryClient();
  const [shown, setShown] = useState<NewPassword | null>(null);
  const [confirmReset, setConfirmReset] = useState<PanchayatAccount | null>(null);
  const accounts = useQuery({ queryKey: ['panchayat-accounts'], queryFn: fetchPanchayatAccounts });

  const reload = () => qc.invalidateQueries({ queryKey: ['panchayat-accounts'] });
  const create = useMutation({
    mutationFn: (row: PanchayatAccount) => createPanchayatAccount(row.location),
    onSuccess: (data) => { setShown(data); reload(); },
    onError: (e: Error) => toast.error(e.message),
  });
  const reset = useMutation({
    mutationFn: (row: PanchayatAccount) => resetPanchayatPassword(row.user_id!),
    onSuccess: (data, row) => { setConfirmReset(null); setShown({ ...data, village: row.village }); reload(); },
    onError: (e: Error) => toast.error(e.message),
  });

  const rows = accounts.data || [];
  const missing = rows.filter((r) => !r.username).length;

  return (
    <div className="space-y-6">
      <div>
        <h2 className="flex items-center gap-2 text-2xl font-bold"><UserCog className="h-6 w-6 text-primary" /> Panchayat accounts</h2>
        <p className="mt-1 max-w-3xl text-sm text-muted-foreground">
          Every village's complaints go to its Gram Panchayat first. They come to the Zilla Parishad when the panchayat
          escalates one, when its deadline passes, or straight away if the village has no login yet.
        </p>
      </div>

      {missing > 0 && (
        <div className="rounded-lg border border-warning/30 bg-warning/10 p-3 text-sm">
          {missing} village{missing > 1 ? 's have' : ' has'} no Gram Panchayat login: complaints from there come to you directly.
        </div>
      )}

      <div className="dashboard-section overflow-x-auto p-0">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Village</TableHead>
              <TableHead>Login</TableHead>
              <TableHead className="hidden md:table-cell">Officer</TableHead>
              <TableHead className="hidden sm:table-cell">Last sign-in</TableHead>
              <TableHead className="text-right">Open</TableHead>
              <TableHead className="text-right"><span className="sr-only">Actions</span></TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {accounts.isLoading && [0, 1, 2, 3].map((i) => (
              <TableRow key={i}><TableCell colSpan={6}><div className="h-6 animate-pulse rounded bg-muted" /></TableCell></TableRow>
            ))}
            {rows.map((r) => (
              <TableRow key={r.location}>
                <TableCell>
                  <div className="font-medium">{r.village}</div>
                  <div className="text-xs text-muted-foreground">{r.taluka ? `${r.taluka} taluka` : r.panchayat_name}</div>
                </TableCell>
                <TableCell>
                  {r.username ? (
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="font-mono text-sm">{r.username}</span>
                      {r.must_change_password && <Badge variant="outline" className="border-warning/40 text-warning">Not signed in yet</Badge>}
                    </div>
                  ) : <Badge variant="outline" className="border-destructive/30 text-destructive">No login</Badge>}
                </TableCell>
                <TableCell className="hidden md:table-cell">
                  <div className="text-sm">{r.name || '—'}</div>
                  {r.phone_number && <div className="text-xs text-muted-foreground">{r.phone_number}</div>}
                </TableCell>
                <TableCell className="hidden text-sm sm:table-cell">{when(r.last_login)}</TableCell>
                <TableCell className="text-right tabular-nums">{r.open_complaints}</TableCell>
                <TableCell className="text-right">
                  {r.username ? (
                    <Button size="sm" variant="outline" onClick={() => setConfirmReset(r)}>
                      <KeyRound className="mr-1.5 h-4 w-4" /> Reset password
                    </Button>
                  ) : (
                    <Button size="sm" disabled={create.isPending} onClick={() => create.mutate(r)}>
                      {create.isPending && create.variables?.location === r.location
                        ? <Loader2 className="mr-1.5 h-4 w-4 animate-spin" /> : <Plus className="mr-1.5 h-4 w-4" />} Make login
                    </Button>
                  )}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
        {accounts.isError && <p className="p-4 text-sm text-destructive">{(accounts.error as Error).message}</p>}
      </div>

      <Dialog open={!!confirmReset} onOpenChange={(o) => !o && setConfirmReset(null)}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>Reset the password of {confirmReset?.username}?</DialogTitle>
            <DialogDescription>Their current password stops working. You get a new one to pass on; they choose their own at the next sign-in.</DialogDescription>
          </DialogHeader>
          <DialogFooter className="gap-2">
            <Button variant="outline" onClick={() => setConfirmReset(null)}>Cancel</Button>
            <Button disabled={reset.isPending} onClick={() => confirmReset && reset.mutate(confirmReset)}>
              {reset.isPending && <Loader2 className="mr-2 h-4 w-4 animate-spin" />} Reset password
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
      <PasswordShown value={shown} onClose={() => setShown(null)} />
    </div>
  );
}
