import { useMemo, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { AnimatePresence, motion } from 'framer-motion';
import {
  CalendarClock, CheckCircle2, Clock, FlaskConical, ListChecks, Loader2, MapPin, Phone, PhoneCall, PhoneMissed, Play, Plus,
  RotateCcw, Upload, UserPlus, Users, XCircle,
} from 'lucide-react';
import { toast } from 'sonner';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { Textarea } from '@/components/ui/textarea';
import {
  addRecipients, Campaign, cancelCampaign, createCampaign, fetchCallMode, fetchCampaigns, fetchLocationOptions, fetchRecipients,
  retryFailedCalls, startCampaign,
} from '@/lib/adminApi';
import { cn } from '@/lib/utils';

const STATUS = {
  scheduled: { label: 'Not started', icon: Clock, cls: 'bg-warning/10 text-warning' },
  in_progress: { label: 'Calling…', icon: PhoneCall, cls: 'bg-primary/10 text-primary' },
  completed: { label: 'Finished', icon: CheckCircle2, cls: 'bg-success/10 text-success' },
  cancelled: { label: 'Cancelled', icon: XCircle, cls: 'bg-muted text-muted-foreground' },
} as const;

const RECIPIENT_LABEL: Record<string, { label: string; cls: string }> = {
  pending: { label: 'Waiting', cls: 'text-muted-foreground' },
  success: { label: 'Answered', cls: 'text-success' },
  busy: { label: 'Busy', cls: 'text-warning' },
  no_answer: { label: 'No answer', cls: 'text-warning' },
  failed: { label: 'Failed', cls: 'text-destructive' },
};

// Pull phone numbers out of pasted text or a CSV, whatever the layout. Same rules as the server:
// "98765 43210" is one number, several numbers may share a line, words (headers, names) are ignored.
const looksLikePhone = (d: string) => /^(\+\d{10,15}|0*(91)?[6-9]\d{9})$/.test(d);
const extractNumbers = (text: string) => {
  const out = new Set<string>();
  for (const chunk of text.split(/[\n\r,;|\t]+/)) {
    const whole = chunk.replace(/[^\d+]/g, '');
    if (looksLikePhone(whole)) { out.add(whole); continue; }
    chunk.split(/\s+/).map((t) => t.replace(/[^\d+]/g, '')).filter(looksLikePhone).forEach((n) => out.add(n));
  }
  return [...out];
};

const fmt = (iso: string) => new Date(iso).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });

// ---------------------------------------------------------------- create dialog
function CreateDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const qc = useQueryClient();
  const [name, setName] = useState('');
  const [message, setMessage] = useState('');
  const [source, setSource] = useState<'village' | 'numbers'>('village');
  const [location, setLocation] = useState('');
  const [pasted, setPasted] = useState('');
  const [fileName, setFileName] = useState('');
  const [when, setWhen] = useState<'manual' | 'later'>('manual');
  const [at, setAt] = useState('');

  const locations = useQuery({ queryKey: ['location-options'], queryFn: fetchLocationOptions, staleTime: 10 * 60_000 });
  const numbers = useMemo(() => extractNumbers(pasted), [pasted]);
  const seconds = Math.max(5, Math.round(message.trim().split(/\s+/).filter(Boolean).length / 2.3));

  const onFile = (file?: File) => {
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => {
      const found = extractNumbers(String(reader.result || ''));
      setPasted((p) => [p.trim(), found.join('\n')].filter(Boolean).join('\n'));
      setFileName(file.name);
      toast.success(`${found.length} numbers found in ${file.name}`);
    };
    reader.readAsText(file);
  };

  const m = useMutation({
    mutationFn: async () => {
      const campaign = await createCampaign({
        name: name.trim(), message: message.trim(),
        scheduled_at: when === 'later' && at ? new Date(at).toISOString() : new Date().toISOString(),
        auto_start: when === 'later',
        target_location: source === 'village' ? location : null,
        phone_numbers: source === 'numbers' ? numbers : [],
      });
      const added = source === 'village' ? await addRecipients(campaign.id, { location }) : null;
      return { campaign, added };
    },
    onSuccess: ({ campaign, added }) => {
      const total = added ? added.total_recipients : campaign.counts.total;
      toast.success(when === 'later'
        ? `Campaign saved with ${total} people. Calls start by themselves on ${fmt(campaign.scheduled_at)}.`
        : `Campaign saved with ${total} people. Press Start when ready.`);
      qc.invalidateQueries({ queryKey: ['campaigns'] });
      onClose();
    },
    onError: (e: Error) => toast.error(e.message),
  });

  const recipientsOk = source === 'village' ? !!location : numbers.length > 0;
  const ok = name.trim() && message.trim() && recipientsOk && (when === 'manual' || at) && !m.isPending;
  const minAt = new Date(Date.now() + 5 * 60_000 - new Date().getTimezoneOffset() * 60_000).toISOString().slice(0, 16);

  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="sm:max-w-xl">
        <DialogHeader>
          <DialogTitle>New calling campaign</DialogTitle>
          <DialogDescription>Each person gets a phone call that reads your message aloud. It works on any phone, no smartphone needed.</DialogDescription>
        </DialogHeader>

        <div className="space-y-5 py-1">
          <div>
            <Label>Campaign name</Label>
            <Input className="mt-1.5" placeholder="Gram Sabha reminder - 15 Nov" value={name} onChange={(e) => setName(e.target.value)} />
          </div>
          <div>
            <Label>Message to read out</Label>
            <Textarea className="mt-1.5" rows={4} value={message} onChange={(e) => setMessage(e.target.value)}
              placeholder="Namaskar. The Gram Sabha will be held on 15 November at 11 am at the Panchayat office. Please attend." />
            <p className="mt-1 text-xs text-muted-foreground">{message.length} characters · about {seconds} seconds per call</p>
          </div>

          <div>
            <Label>Who to call</Label>
            <Tabs value={source} onValueChange={(v) => setSource(v as typeof source)} className="mt-1.5">
              {/* phones: the two labels wrap onto two lines instead of being cut off */}
              <TabsList className="grid h-auto w-full grid-cols-2">
                <TabsTrigger value="village" className="h-full gap-1.5 whitespace-normal py-2 text-xs leading-tight sm:text-sm"><MapPin className="h-4 w-4 shrink-0" /> Everyone in a village</TabsTrigger>
                <TabsTrigger value="numbers" className="h-full gap-1.5 whitespace-normal py-2 text-xs leading-tight sm:text-sm"><ListChecks className="h-4 w-4 shrink-0" /> A list of numbers</TabsTrigger>
              </TabsList>
              <TabsContent value="village" className="mt-3">
                <Select value={location} onValueChange={setLocation}>
                  <SelectTrigger><SelectValue placeholder={locations.isLoading ? 'Loading villages…' : 'Choose a village or town'} /></SelectTrigger>
                  <SelectContent>
                    {(locations.data || []).slice().sort((a, b) => a.name.localeCompare(b.name)).map((l) => (
                      <SelectItem key={l.id} value={l.id}>{l.name}{l.taluka ? ` · ${l.taluka}` : ''}</SelectItem>
                    ))}
                  </SelectContent>
                </Select>
                <p className="mt-1 text-xs text-muted-foreground">Calls every citizen registered in the app from this place.</p>
              </TabsContent>
              <TabsContent value="numbers" className="mt-3 space-y-2">
                <Textarea rows={4} placeholder={'98765 43210\n+91 81234 56789'} value={pasted} onChange={(e) => setPasted(e.target.value)} />
                <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
                  <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-md border px-2.5 py-1.5 font-medium text-foreground transition-colors hover:bg-muted">
                    <Upload className="h-3.5 w-3.5" /> Upload CSV
                    <input type="file" accept=".csv,.txt" className="sr-only" onChange={(e) => onFile(e.target.files?.[0])} />
                  </label>
                  {fileName && <span>{fileName}</span>}
                  <span className="ml-auto">{numbers.length} numbers</span>
                </div>
              </TabsContent>
            </Tabs>
          </div>

          <div>
            <Label>When</Label>
            <div className="mt-1.5 grid grid-cols-2 gap-2">
              {([['manual', 'I will start it', Play], ['later', 'At a set time', CalendarClock]] as const).map(([v, label, Icon]) => (
                <button key={v} type="button" onClick={() => setWhen(v)}
                  className={cn('flex items-center gap-2 rounded-lg border p-3 text-left text-sm transition-colors',
                    when === v ? 'border-primary bg-primary/5 text-foreground' : 'text-muted-foreground hover:bg-muted')}>
                  <Icon className="h-4 w-4" /> {label}
                </button>
              ))}
            </div>
            {when === 'later' && (
              <Input type="datetime-local" className="mt-2" min={minAt} value={at} onChange={(e) => setAt(e.target.value)} />
            )}
          </div>
        </div>

        <DialogFooter>
          <Button variant="outline" onClick={onClose}>Cancel</Button>
          <Button disabled={!ok} onClick={() => m.mutate()}>
            {m.isPending && <Loader2 className="mr-2 h-4 w-4 animate-spin" />} Save campaign
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

// ---------------------------------------------------------------- recipients dialog
function RecipientsDialog({ campaign, onClose }: { campaign: Campaign; onClose: () => void }) {
  const qc = useQueryClient();
  const [filter, setFilter] = useState('');
  const [extra, setExtra] = useState('');
  const list = useQuery({
    queryKey: ['recipients', campaign.id, filter],
    queryFn: () => fetchRecipients(campaign.id, filter || undefined),
    refetchInterval: campaign.status === 'in_progress' ? 3000 : false,
  });
  const add = useMutation({
    mutationFn: () => addRecipients(campaign.id, { numbers: extractNumbers(extra).join(' ') }),
    onSuccess: (r) => {
      toast.success(`${r.added} added${r.duplicates ? `, ${r.duplicates} already there` : ''}${r.invalid ? `, ${r.invalid} not valid` : ''}`);
      setExtra('');
      qc.invalidateQueries({ queryKey: ['recipients', campaign.id] });
      qc.invalidateQueries({ queryKey: ['campaigns'] });
    },
    onError: (e: Error) => toast.error(e.message),
  });
  const c = campaign.counts;
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="flex max-h-[calc(100dvh-2rem)] flex-col overflow-hidden sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>{campaign.name}</DialogTitle>
          <DialogDescription>{c.total} people · {c.success} answered · {c.busy + c.no_answer + c.failed} not reached · {c.pending} waiting</DialogDescription>
        </DialogHeader>
        <div className="flex flex-wrap gap-1.5">
          {[['', 'All'], ['success', 'Answered'], ['no_answer', 'No answer'], ['busy', 'Busy'], ['failed', 'Failed'], ['pending', 'Waiting']].map(([v, l]) => (
            <Button key={v} size="sm" variant={filter === v ? 'default' : 'outline'} className="h-8 text-xs" onClick={() => setFilter(v)}>{l}</Button>
          ))}
        </div>
        <div className="min-h-[160px] flex-1 overflow-y-auto rounded-lg border">
          {list.isLoading ? (
            <div className="flex items-center justify-center gap-2 p-8 text-sm text-muted-foreground"><Loader2 className="h-4 w-4 animate-spin" /> Loading…</div>
          ) : list.data?.length ? (
            <table className="w-full text-sm">
              <tbody className="divide-y">
                {list.data.map((r) => (
                  <tr key={r.id}>
                    <td className="whitespace-nowrap px-3 py-2 font-mono text-xs">{r.phone_number}</td>
                    <td className={cn('px-3 py-2 text-xs font-medium', RECIPIENT_LABEL[r.status]?.cls)}>{RECIPIENT_LABEL[r.status]?.label ?? r.status}</td>
                    <td className="px-3 py-2 text-right text-xs text-muted-foreground">
                      {r.duration ? `${r.duration}s` : ''}{r.attempted_at ? ` · ${fmt(r.attempted_at)}` : ''}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : <div className="p-8 text-center text-sm text-muted-foreground">Nobody here.</div>}
        </div>
        {campaign.status === 'scheduled' && (
          <div className="space-y-2">
            <Label>Add more numbers</Label>
            <div className="flex gap-2">
              <Input placeholder="98765 43210, 81234 56789" value={extra} onChange={(e) => setExtra(e.target.value)} />
              <Button disabled={!extractNumbers(extra).length || add.isPending} onClick={() => add.mutate()}><UserPlus className="h-4 w-4" /></Button>
            </div>
          </div>
        )}
      </DialogContent>
    </Dialog>
  );
}

// ---------------------------------------------------------------- page
export function BulkCallingPage() {
  const qc = useQueryClient();
  const [creating, setCreating] = useState(false);
  const [viewing, setViewing] = useState<Campaign | null>(null);

  const mode = useQuery({ queryKey: ['call-mode'], queryFn: fetchCallMode, staleTime: 5 * 60_000 });
  const campaigns = useQuery({
    queryKey: ['campaigns'],
    queryFn: fetchCampaigns,
    refetchInterval: (q) => ((q.state.data || []).some((c) => c.status === 'in_progress') ? 3000 : 30000),
  });
  const list = useMemo(() => campaigns.data || [], [campaigns.data]);

  const after = (msg: string) => () => { toast.success(msg); qc.invalidateQueries({ queryKey: ['campaigns'] }); };
  const start = useMutation({ mutationFn: startCampaign, onSuccess: after('Calls started'), onError: (e: Error) => toast.error(e.message) });
  const cancel = useMutation({ mutationFn: (id: string) => cancelCampaign(id), onSuccess: after('Campaign cancelled'), onError: (e: Error) => toast.error(e.message) });
  const retry = useMutation({
    mutationFn: retryFailedCalls,
    onSuccess: (r) => { toast.success(`Calling ${r.retried} people again`); qc.invalidateQueries({ queryKey: ['campaigns'] }); },
    onError: (e: Error) => toast.error(e.message),
  });

  const totals = useMemo(() => list.reduce((t, c) => ({
    reached: t.reached + c.counts.success,
    missed: t.missed + c.counts.busy + c.counts.no_answer + c.counts.failed,
    waiting: t.waiting + (c.status === 'scheduled' ? 1 : 0),
  }), { reached: 0, missed: 0, waiting: 0 }), [list]);

  // keep the open recipients dialog in sync with live counts
  const viewingLive = viewing ? list.find((c) => c.id === viewing.id) || viewing : null;

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h2 className="text-2xl font-bold">Bulk calling</h2>
          <p className="text-muted-foreground">Voice calls that read a message to every citizen of a village, for meetings, camps and alerts.</p>
        </div>
        <Button className="bg-accent text-accent-foreground hover:bg-accent/90" onClick={() => setCreating(true)}>
          <Plus className="mr-2 h-4 w-4" /> New campaign
        </Button>
      </div>

      {mode.data?.mode === 'simulated' && (
        <motion.div initial={{ opacity: 0, y: -4 }} animate={{ opacity: 1, y: 0 }}
          className="flex items-start gap-3 rounded-xl border border-warning/30 bg-warning/5 p-4 text-sm">
          <FlaskConical className="mt-0.5 h-4 w-4 shrink-0 text-warning" />
          <div>
            <span className="font-medium">Test mode.</span>{' '}
            <span className="text-muted-foreground">
              No calling account (Twilio) is connected, so calls are simulated. Recipients, progress and reports work exactly as they will with real calls.
            </span>
          </div>
        </motion.div>
      )}

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        {[
          { label: 'Campaigns', value: list.length, icon: Phone, tone: 'bg-primary/10 text-primary' },
          { label: 'People reached', value: totals.reached, icon: PhoneCall, tone: 'bg-success/10 text-success' },
          { label: 'Not reached', value: totals.missed, icon: PhoneMissed, tone: 'bg-destructive/10 text-destructive' },
          { label: 'Not started yet', value: totals.waiting, icon: Clock, tone: 'bg-warning/10 text-warning' },
        ].map((s, i) => (
          <motion.div key={s.label} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0, transition: { delay: i * 0.05 } }}
            className="flex items-center gap-2.5 rounded-xl border bg-card p-3 shadow-sm sm:gap-3 sm:p-4">
            <div className={cn('flex h-9 w-9 shrink-0 items-center justify-center rounded-lg sm:h-10 sm:w-10', s.tone)}><s.icon className="h-4 w-4 sm:h-5 sm:w-5" /></div>
            <div className="min-w-0">
              <div className="text-xl font-semibold leading-none">{campaigns.isLoading ? '–' : s.value}</div>
              <div className="mt-1 text-xs text-muted-foreground">{s.label}</div>
            </div>
          </motion.div>
        ))}
      </div>

      {campaigns.isLoading ? (
        <div className="space-y-3">{[0, 1].map((i) => <div key={i} className="h-40 animate-pulse rounded-xl bg-muted" />)}</div>
      ) : campaigns.isError ? (
        <Card><CardContent className="py-12 text-center text-sm text-destructive">Could not load campaigns.</CardContent></Card>
      ) : list.length === 0 ? (
        <Card><CardContent className="py-14 text-center text-muted-foreground">
          <Phone className="mx-auto mb-3 h-10 w-10 opacity-30" /> No campaigns yet. Create one to call a whole village at once.
        </CardContent></Card>
      ) : (
        <div className="space-y-3">
          <AnimatePresence initial={false}>
            {list.map((c, i) => {
              const st = STATUS[c.status];
              const missed = c.counts.busy + c.counts.no_answer + c.counts.failed;
              const done = c.counts.success + missed;
              const pct = c.counts.total ? Math.round((done / c.counts.total) * 100) : 0;
              return (
                <motion.div key={c.id} layout initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0, transition: { delay: Math.min(i * 0.04, 0.3) } }}>
                  <Card className="transition-shadow hover:shadow-md">
                    <CardContent className="flex flex-col gap-4 p-5 lg:flex-row lg:items-center">
                      <div className="min-w-0 flex-1 space-y-2">
                        <div className="flex flex-wrap items-center gap-2">
                          <h3 className="font-semibold">{c.name}</h3>
                          <span className={cn('inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium', st.cls)}>
                            <st.icon className={cn('h-3 w-3', c.status === 'in_progress' && 'animate-pulse')} /> {st.label}
                          </span>
                          {c.status === 'scheduled' && c.auto_start && (
                            <Badge variant="outline" className="gap-1 font-normal"><CalendarClock className="h-3 w-3" /> Starts {fmt(c.scheduled_at)}</Badge>
                          )}
                        </div>
                        <p className="line-clamp-2 text-sm text-muted-foreground">“{c.message}”</p>
                        <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
                          <span className="inline-flex items-center gap-1"><Users className="h-3.5 w-3.5" /> {c.counts.total} people</span>
                          {c.target_location_name && <span className="inline-flex items-center gap-1"><MapPin className="h-3.5 w-3.5" /> {c.target_location_name}</span>}
                          <span>Created {fmt(c.created_at)}{c.created_by_name ? ` by ${c.created_by_name}` : ''}</span>
                        </div>
                      </div>

                      <div className="w-full shrink-0 space-y-3 lg:w-80">
                        <div className="rounded-lg bg-muted/50 p-3">
                          <div className="mb-2 flex justify-between text-xs">
                            <span className="font-medium">{done} of {c.counts.total} called</span>
                            <span className="text-muted-foreground">{pct}%</span>
                          </div>
                          {/* stacked bar: answered / not reached */}
                          <div className="flex h-2 overflow-hidden rounded-full bg-secondary">
                            <motion.div className="bg-success" initial={{ width: 0 }}
                              animate={{ width: `${c.counts.total ? (c.counts.success / c.counts.total) * 100 : 0}%` }} transition={{ duration: 0.6 }} />
                            <motion.div className="bg-destructive/70" initial={{ width: 0 }}
                              animate={{ width: `${c.counts.total ? (missed / c.counts.total) * 100 : 0}%` }} transition={{ duration: 0.6 }} />
                          </div>
                          <div className="mt-2 flex justify-between text-xs">
                            <span className="text-success">{c.counts.success} answered</span>
                            <span className="text-destructive">{missed} not reached</span>
                          </div>
                        </div>
                        <div className="flex flex-wrap gap-2">
                          {c.status === 'scheduled' && (
                            <Button size="sm" className="flex-1" disabled={!c.counts.total || start.isPending} onClick={() => start.mutate(c.id)}>
                              <Play className="mr-1 h-3.5 w-3.5" /> Start now
                            </Button>
                          )}
                          {c.status === 'completed' && missed > 0 && (
                            <Button size="sm" variant="outline" className="flex-1" disabled={retry.isPending} onClick={() => retry.mutate(c.id)}>
                              <RotateCcw className="mr-1 h-3.5 w-3.5" /> Call {missed} again
                            </Button>
                          )}
                          <Button size="sm" variant="outline" className="flex-1" onClick={() => setViewing(c)}>
                            <ListChecks className="mr-1 h-3.5 w-3.5" /> People
                          </Button>
                          {(c.status === 'scheduled' || c.status === 'in_progress') && (
                            <Button size="sm" variant="ghost" className="text-destructive hover:bg-destructive/10 hover:text-destructive"
                              disabled={cancel.isPending} onClick={() => cancel.mutate(c.id)}>
                              {c.status === 'in_progress' ? 'Stop' : 'Cancel'}
                            </Button>
                          )}
                        </div>
                      </div>
                    </CardContent>
                  </Card>
                </motion.div>
              );
            })}
          </AnimatePresence>
        </div>
      )}

      {creating && <CreateDialog open onClose={() => setCreating(false)} />}
      {viewingLive && <RecipientsDialog campaign={viewingLive} onClose={() => setViewing(null)} />}
    </div>
  );
}
