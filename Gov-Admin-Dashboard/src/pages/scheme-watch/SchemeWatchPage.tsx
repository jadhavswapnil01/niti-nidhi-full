import { useMemo, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { AnimatePresence, motion } from 'framer-motion';
import {
  BellRing, CalendarClock, CheckCircle2, Clock, ExternalLink, Landmark, Loader2, Newspaper, Play, Plus, Radar,
  RefreshCw, Rss, Settings2, ShieldCheck, Trash2, XCircle, type LucideIcon,
} from 'lucide-react';
import { toast } from 'sonner';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Switch } from '@/components/ui/switch';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { Textarea } from '@/components/ui/textarea';
import { useAuth } from '@/context/AuthContext';
import {
  convertLead, createFeed, deleteFeed, dismissLead, fetchLeads, fetchScheduler, JobRun, runJobNow,
  SchemeFeed, SchemeLead, SchedulerSettings, updateFeed, updateScheduler,
} from '@/lib/adminApi';
import { cn } from '@/lib/utils';
import { SchemeFormDialog } from '@/components/schemes/SchemeFormDialog';
import { emptyScheme } from '@/components/schemes/schemeForm';

const JOB_LABEL: Record<JobRun['job'], string> = {
  scheme_sync: 'Scheme sync & alerts', sla: 'Complaint deadlines', reminders: 'Deadline reminders', learning: 'Complaint model upkeep',
  push_check: 'Phone push delivery', translate: 'Hindi & Marathi translation',
};

const when = (iso?: string | null) => {
  if (!iso) return '—';
  const d = new Date(iso);
  const diff = (Date.now() - d.getTime()) / 60000;
  if (diff >= 0 && diff < 1) return 'just now';
  if (diff >= 0 && diff < 60) return `${Math.round(diff)} min ago`;
  if (diff < 0 && diff > -60) return `in ${Math.round(-diff)} min`;
  return d.toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
};

const summariseRun = (run: JobRun) => {
  const s = run.stats || {};
  if (run.status === 'error') return run.message || 'Failed';
  if (run.status === 'skipped') return run.message || 'Skipped';
  if (run.job === 'scheme_sync') {
    const a = s.announce || {};
    return `${s.created ?? 0} new schemes · ${s.leads ?? 0} leads · ${a.citizens_alerted ?? 0} citizens alerted`;
  }
  if (run.job === 'sla') return `${s.escalated ?? 0} complaints escalated`;
  if (run.job === 'reminders') return `${s.reminders_sent ?? 0} reminders · ${s.schemes_closed ?? 0} schemes closed`;
  if (run.job === 'learning') {
    return s.retrained
      ? `Retrained with ${s.confirmed_complaints ?? 0} confirmed complaints`
      : 'No new confirmed categories, model unchanged';
  }
  if (run.job === 'translate') {
    if (s.note) return String(s.note);
    return `${s.translated ?? 0} texts translated${s.waiting ? ` · ${s.waiting} waiting` : ' · all done'}`;
  }
  if (run.job === 'push_check') {
    if (s.note) return String(s.note);
    if (s.hint) return String(s.hint);  // e.g. FCM key not uploaded to Expo
    const failed = Object.values(s.errors || {}).reduce((n, v) => n + v, 0);
    return s.checked ? `${s.delivered ?? 0} of ${s.checked} pushes delivered${failed ? ` · ${failed} failed` : ''}` : 'No pushes to check';
  }
  return '';
};

const HOURS = Array.from({ length: 24 }, (_, h) => ({
  value: String(h),
  label: new Date(2000, 0, 1, h).toLocaleTimeString('en-IN', { hour: 'numeric', hour12: true }),
}));

const SourceBadge = ({ type }: { type: SchemeFeed['source_type'] }) =>
  type === 'official' ? (
    <Badge className="bg-primary/10 text-primary hover:bg-primary/10 gap-1"><Landmark className="h-3 w-3" /> Official govt</Badge>
  ) : type === 'news' ? (
    <Badge variant="secondary" className="gap-1"><Newspaper className="h-3 w-3" /> News</Badge>
  ) : (
    <Badge variant="outline" className="gap-1"><Rss className="h-3 w-3" /> Dataset</Badge>
  );

const StatPill = ({ icon: Icon, label, value, tone }: { icon: LucideIcon; label: string; value: number | string; tone: string }) => (
  <motion.div layout initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }}
    className="flex items-center gap-2.5 rounded-xl border bg-card px-3 py-3 shadow-sm sm:gap-3 sm:px-4">
    <div className={cn('flex h-9 w-9 shrink-0 items-center justify-center rounded-lg', tone)}><Icon className="h-4 w-4" /></div>
    <div className="min-w-0">
      <div className="text-lg font-semibold leading-none">{value}</div>
      <div className="mt-1 text-xs text-muted-foreground">{label}</div>
    </div>
  </motion.div>
);

// ---------------------------------------------------------------- convert dialog
function ConvertDialog({ lead, onClose, syncMinutes }: { lead: SchemeLead; onClose: () => void; syncMinutes: number }) {
  const qc = useQueryClient();
  return (
    <SchemeFormDialog
      open
      title="Add as a scheme"
      description="Check the official announcement, then fill in who can apply and what they get. Eligibility you write here is used to alert matching citizens."
      aside={(
        <a href={lead.link} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-sm text-primary hover:underline">
          <ExternalLink className="h-3.5 w-3.5" /> Open source article
        </a>
      )}
      initial={{ ...emptyScheme, name: lead.title, description: lead.summary, source_url: lead.link }}
      submitLabel="Add scheme"
      onSubmit={(payload) => convertLead(lead.id, payload)}
      onDone={() => {
        toast.success(`Scheme added. Citizens whose profile matches will be alerted within ${syncMinutes} minutes.`);
        qc.invalidateQueries({ queryKey: ['scheme-leads'] });
        qc.invalidateQueries({ queryKey: ['scheduler'] });
        qc.invalidateQueries({ queryKey: ['admin-schemes'] });
        onClose();
      }}
      onClose={onClose}
    />
  );
}

// ---------------------------------------------------------------- add source dialog
function AddFeedDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const qc = useQueryClient();
  const [f, setF] = useState({ name: '', kind: 'rss', source_type: 'official', url: '', headerName: '', headerValue: '', trusted: false });
  const m = useMutation({
    mutationFn: () => createFeed({
      name: f.name, kind: f.kind as SchemeFeed['kind'], source_type: f.source_type as SchemeFeed['source_type'], url: f.url,
      trusted: f.kind === 'json' && f.trusted, enabled: true,
      headers: f.headerName && f.headerValue ? { [f.headerName]: f.headerValue } : {},
    }),
    onSuccess: () => { toast.success('Source added. It will be read on the next sync.'); qc.invalidateQueries({ queryKey: ['scheduler'] }); onClose(); },
    onError: (e: Error) => toast.error(e.message),
  });
  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Add a scheme source</DialogTitle>
          <DialogDescription>
            Only authorised government sites (press releases, department open-data feeds) or reputable news outlets.
            Use feeds they publish for syndication (RSS) or APIs you have a key for.
          </DialogDescription>
        </DialogHeader>
        <div className="grid gap-3">
          <div><Label>Name</Label><Input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} placeholder="Agriculture Dept. - press releases" /></div>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div>
              <Label>Type</Label>
              <Select value={f.kind} onValueChange={(v) => setF({ ...f, kind: v })}>
                <SelectTrigger><SelectValue /></SelectTrigger>
                <SelectContent>
                  <SelectItem value="rss">RSS / Atom feed</SelectItem>
                  <SelectItem value="json">JSON scheme list (API)</SelectItem>
                </SelectContent>
              </Select>
            </div>
            <div>
              <Label>Publisher</Label>
              <Select value={f.source_type} onValueChange={(v) => setF({ ...f, source_type: v })}>
                <SelectTrigger><SelectValue /></SelectTrigger>
                <SelectContent>
                  <SelectItem value="official">Government (authorised)</SelectItem>
                  <SelectItem value="news">Reputable news outlet</SelectItem>
                </SelectContent>
              </Select>
            </div>
          </div>
          <div><Label>URL</Label><Input type="url" inputMode="url" autoCapitalize="none" value={f.url} onChange={(e) => setF({ ...f, url: e.target.value })} placeholder="https://..." /></div>
          {f.kind === 'json' && (
            <>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <div><Label>API key header (optional)</Label><Input value={f.headerName} onChange={(e) => setF({ ...f, headerName: e.target.value })} placeholder="api-key" /></div>
                <div><Label>API key value</Label><Input type="password" value={f.headerValue} onChange={(e) => setF({ ...f, headerValue: e.target.value })} /></div>
              </div>
              <label className="flex items-center gap-2 text-sm">
                <Switch checked={f.trusted} onCheckedChange={(v) => setF({ ...f, trusted: v })} />
                Official structured data - publish schemes as verified
              </label>
            </>
          )}
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={onClose}>Cancel</Button>
          <Button disabled={!f.name || !f.url || m.isPending} onClick={() => m.mutate()}>Add source</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

// ---------------------------------------------------------------- page
const TABS = ['review', 'sources', 'schedule'] as const;

export default function SchemeWatchPage() {
  const { user } = useAuth();
  const [params, setParams] = useSearchParams();
  const tab = (TABS as readonly string[]).includes(params.get('tab') || '') ? params.get('tab')! : 'review';
  const isZP = user?.role === 'zilla_parishad_admin';
  const qc = useQueryClient();
  const [leadFilter, setLeadFilter] = useState<'new' | 'converted' | 'dismissed' | 'all'>('new');
  const [converting, setConverting] = useState<SchemeLead | null>(null);
  const [addingFeed, setAddingFeed] = useState(false);
  const [draft, setDraft] = useState<Partial<SchedulerSettings> | null>(null);

  const scheduler = useQuery({ queryKey: ['scheduler'], queryFn: fetchScheduler, refetchInterval: 30000 });
  const leads = useQuery({ queryKey: ['scheme-leads', leadFilter], queryFn: () => fetchLeads(leadFilter) });

  const settings = useMemo(() => ({ ...(scheduler.data?.settings || {}), ...(draft || {}) }) as SchedulerSettings, [scheduler.data, draft]);
  const syncMinutes = scheduler.data?.settings.scheme_sync_interval_minutes ?? 30;

  const saveSettings = useMutation({
    mutationFn: () => updateScheduler(draft || {}),
    onSuccess: (d) => { qc.setQueryData(['scheduler'], d); setDraft(null); toast.success('Schedule saved - applies from the next check.'); },
    onError: (e: Error) => toast.error(e.message),
  });
  const runNow = useMutation({
    mutationFn: (job: JobRun['job']) => runJobNow(job),
    onSuccess: (_d, job) => {
      toast.success(`${JOB_LABEL[job]} started. Results appear below in a few seconds.`);
      setTimeout(() => qc.invalidateQueries({ queryKey: ['scheduler'] }), 4000);
      setTimeout(() => { qc.invalidateQueries({ queryKey: ['scheduler'] }); qc.invalidateQueries({ queryKey: ['scheme-leads'] }); }, 15000);
    },
    onError: (e: Error) => toast.error(e.message),
  });
  const dismiss = useMutation({
    mutationFn: (id: string) => dismissLead(id),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['scheme-leads'] }); qc.invalidateQueries({ queryKey: ['scheduler'] }); },
    onError: (e: Error) => toast.error(e.message),
  });
  const toggleFeed = useMutation({
    mutationFn: ({ id, enabled }: { id: string; enabled: boolean }) => updateFeed(id, { enabled }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['scheduler'] }),
    onError: (e: Error) => toast.error(e.message),
  });
  const removeFeed = useMutation({
    mutationFn: (id: string) => deleteFeed(id),
    onSuccess: () => { toast.success('Source removed'); qc.invalidateQueries({ queryKey: ['scheduler'] }); },
    onError: (e: Error) => toast.error(e.message),
  });

  const overview = scheduler.data;
  const leadList = leads.data?.results || [];

  return (
    <div className="space-y-6">
      <motion.div initial={{ opacity: 0, y: -6 }} animate={{ opacity: 1, y: 0 }} className="flex flex-col gap-1 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h2 className="flex items-center gap-2 text-2xl font-bold"><Radar className="h-6 w-6 text-primary" /> Scheme Watch</h2>
          <p className="text-muted-foreground">
            New schemes from authorised government sources and reputable news, reviewed by officials before citizens are alerted.
          </p>
        </div>
        <div className="text-sm text-muted-foreground">
          Next sync: <span className="font-medium text-foreground">{when(overview?.next_runs?.scheme_sync)}</span>
        </div>
      </motion.div>

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <StatPill icon={BellRing} label="Leads waiting for review" value={overview?.leads_waiting ?? '–'} tone="bg-accent/15 text-accent" />
        <StatPill icon={ShieldCheck} label="Imported schemes to verify" value={overview?.unverified_schemes ?? '–'} tone="bg-warning/15 text-warning" />
        <StatPill icon={CalendarClock} label={`Sync every (minutes)`} value={syncMinutes} tone="bg-primary/10 text-primary" />
        <StatPill icon={Rss} label="Active sources" value={overview ? overview.feeds.filter((f) => f.enabled).length : '–'} tone="bg-success/15 text-success" />
      </div>

      <Tabs value={tab} onValueChange={(v) => setParams(v === 'review' ? {} : { tab: v }, { replace: true })}>
        <TabsList className="w-full justify-start overflow-x-auto sm:w-auto">
          <TabsTrigger value="review" className="gap-1.5"><BellRing className="h-4 w-4" /> Review queue</TabsTrigger>
          <TabsTrigger value="sources" className="gap-1.5"><Rss className="h-4 w-4" /> Sources</TabsTrigger>
          <TabsTrigger value="schedule" className="gap-1.5"><Settings2 className="h-4 w-4" /> Schedule</TabsTrigger>
        </TabsList>

        {/* ------------------------------------------------ review */}
        <TabsContent value="review" className="mt-4 space-y-4">
          <div className="flex flex-wrap gap-2">
            {(['new', 'converted', 'dismissed', 'all'] as const).map((f) => (
              <Button key={f} size="sm" variant={leadFilter === f ? 'default' : 'outline'} onClick={() => setLeadFilter(f)}>
                {{ new: 'Waiting', converted: 'Added as scheme', dismissed: 'Dismissed', all: 'All' }[f]}
              </Button>
            ))}
          </div>
          {leads.isLoading ? (
            <div className="space-y-3">{[0, 1, 2].map((i) => <div key={i} className="h-28 animate-pulse rounded-xl bg-muted" />)}</div>
          ) : leadList.length === 0 ? (
            <Card><CardContent className="py-12 text-center text-muted-foreground">
              <CheckCircle2 className="mx-auto mb-3 h-10 w-10 text-success" />
              Nothing waiting. New announcements from the sources appear here after each sync.
            </CardContent></Card>
          ) : (
            <motion.div layout className="space-y-3">
              <AnimatePresence initial={false}>
                {leadList.map((lead, i) => (
                  <motion.div key={lead.id} layout initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0, transition: { delay: Math.min(i * 0.04, 0.3) } }}
                    exit={{ opacity: 0, x: 40, transition: { duration: 0.2 } }}>
                    <Card className="transition-shadow hover:shadow-md">
                      <CardContent className="flex flex-col gap-3 p-4 sm:flex-row sm:items-start">
                        <div className="min-w-0 flex-1 space-y-2">
                          <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
                            <SourceBadge type={lead.source_type} />
                            <span>{lead.feed_name}</span>
                            <span>·</span>
                            <span>{when(lead.published_at)}</span>
                            {lead.status !== 'new' && (
                              <Badge variant="outline">{lead.status === 'converted' ? `Added: ${lead.scheme_name}` : 'Dismissed'}</Badge>
                            )}
                          </div>
                          <a href={lead.link} target="_blank" rel="noreferrer" className="block font-semibold leading-snug hover:text-primary hover:underline">
                            {lead.title}
                          </a>
                          {lead.summary && <p className="line-clamp-2 text-sm text-muted-foreground">{lead.summary}</p>}
                          <div className="flex flex-wrap gap-1">
                            {lead.matched_keywords.map((k) => <Badge key={k} variant="secondary" className="font-normal">{k}</Badge>)}
                          </div>
                        </div>
                        {lead.status === 'new' && (
                          <div className="flex shrink-0 gap-2 sm:flex-col">
                            {isZP && <Button size="sm" onClick={() => setConverting(lead)}><Plus className="mr-1 h-4 w-4" /> Add as scheme</Button>}
                            <Button size="sm" variant="outline" disabled={dismiss.isPending} onClick={() => dismiss.mutate(lead.id)}>
                              <XCircle className="mr-1 h-4 w-4" /> Not a scheme
                            </Button>
                          </div>
                        )}
                      </CardContent>
                    </Card>
                  </motion.div>
                ))}
              </AnimatePresence>
            </motion.div>
          )}
        </TabsContent>

        {/* ------------------------------------------------ sources */}
        <TabsContent value="sources" className="mt-4 space-y-4">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <p className="text-sm text-muted-foreground">robots.txt is checked before every read. Headlines only become leads; nothing is published without review.</p>
            {isZP && <Button size="sm" className="shrink-0 self-start sm:self-auto" onClick={() => setAddingFeed(true)}><Plus className="mr-1 h-4 w-4" /> Add source</Button>}
          </div>
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
            {(overview?.feeds || []).map((feed, i) => (
              <motion.div key={feed.id} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0, transition: { delay: i * 0.05 } }}>
                <Card className={cn('h-full', !feed.enabled && 'opacity-60')}>
                  <CardHeader className="pb-2">
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <CardTitle className="truncate text-base">{feed.name}</CardTitle>
                        <CardDescription className="truncate">{feed.url}</CardDescription>
                      </div>
                      {isZP && <Switch checked={feed.enabled} onCheckedChange={(v) => toggleFeed.mutate({ id: feed.id, enabled: v })} />}
                    </div>
                  </CardHeader>
                  <CardContent className="space-y-2 text-sm">
                    <div className="flex flex-wrap items-center gap-2">
                      <SourceBadge type={feed.source_type} />
                      {feed.kind !== 'hf_dataset' && <Badge variant="outline">{feed.kind.toUpperCase()}</Badge>}
                      {feed.trusted && <Badge className="bg-success/15 text-success hover:bg-success/15">Publishes verified</Badge>}
                    </div>
                    <div className="flex items-center gap-1.5 text-muted-foreground">
                      <Clock className="h-3.5 w-3.5" /> {feed.last_synced_at ? when(feed.last_synced_at) : 'not read yet'}
                    </div>
                    <p className={cn('text-xs', feed.last_status.startsWith('error') ? 'text-destructive' : 'text-muted-foreground')}>{feed.last_status || '—'}</p>
                    {isZP && feed.kind !== 'hf_dataset' && (
                      <Button size="sm" variant="ghost" className="h-8 px-2 text-destructive"
                        onClick={() => window.confirm(`Remove "${feed.name}"? Its review-queue items are removed too. To pause it instead, use the switch.`) && removeFeed.mutate(feed.id)}>
                        <Trash2 className="mr-1 h-3.5 w-3.5" /> Remove
                      </Button>
                    )}
                  </CardContent>
                </Card>
              </motion.div>
            ))}
          </div>
        </TabsContent>

        {/* ------------------------------------------------ schedule */}
        <TabsContent value="schedule" className="mt-4 grid grid-cols-1 gap-4 lg:grid-cols-5">
          <Card className="lg:col-span-2">
            <CardHeader>
              <CardTitle className="text-base">Schedule</CardTitle>
              <CardDescription>{isZP ? 'Set by the district authority.' : 'Only the Zilla Parishad can change this.'}</CardDescription>
            </CardHeader>
            <CardContent className="space-y-5">
              <label className="flex items-center justify-between gap-4">
                <span className="text-sm">Look for new schemes automatically</span>
                <Switch disabled={!isZP} checked={!!settings.scheme_sync_enabled} onCheckedChange={(v) => setDraft({ ...draft, scheme_sync_enabled: v })} />
              </label>
              <div className="space-y-2">
                <Label>Check every (minutes)</Label>
                <div className="flex flex-wrap gap-2">
                  {[15, 30, 60, 180, 720].map((m) => (
                    <Button key={m} type="button" size="sm" disabled={!isZP} variant={settings.scheme_sync_interval_minutes === m ? 'default' : 'outline'}
                      onClick={() => setDraft({ ...draft, scheme_sync_interval_minutes: m })}>
                      {m < 60 ? `${m} min` : `${m / 60} h`}
                    </Button>
                  ))}
                  <Input type="number" min={5} max={1440} disabled={!isZP} className="h-9 w-24"
                    value={settings.scheme_sync_interval_minutes ?? ''}
                    onChange={(e) => setDraft({ ...draft, scheme_sync_interval_minutes: Number(e.target.value) })} />
                </div>
              </div>
              <label className="flex items-center justify-between gap-4">
                <span className="text-sm">Alert citizens whose profile matches a new scheme</span>
                <Switch disabled={!isZP} checked={!!settings.notify_new_schemes} onCheckedChange={(v) => setDraft({ ...draft, notify_new_schemes: v })} />
              </label>
              <label className="flex items-center justify-between gap-4">
                <span className="text-sm">Remind citizens before saved schemes close</span>
                <Switch disabled={!isZP} checked={!!settings.reminders_enabled} onCheckedChange={(v) => setDraft({ ...draft, reminders_enabled: v })} />
              </label>
              <div className="space-y-2">
                <Label>Quiet hours for phone pushes</Label>
                <div className="flex flex-wrap items-center gap-2 text-sm">
                  <span className="text-muted-foreground">From</span>
                  <Select disabled={!isZP} value={String(settings.quiet_hours_start ?? 21)} onValueChange={(v) => setDraft({ ...draft, quiet_hours_start: Number(v) })}>
                    <SelectTrigger className="w-28"><SelectValue /></SelectTrigger>
                    <SelectContent>{HOURS.map((h) => <SelectItem key={h.value} value={h.value}>{h.label}</SelectItem>)}</SelectContent>
                  </Select>
                  <span className="text-muted-foreground">to</span>
                  <Select disabled={!isZP} value={String(settings.quiet_hours_end ?? 7)} onValueChange={(v) => setDraft({ ...draft, quiet_hours_end: Number(v) })}>
                    <SelectTrigger className="w-28"><SelectValue /></SelectTrigger>
                    <SelectContent>{HOURS.map((h) => <SelectItem key={h.value} value={h.value}>{h.label}</SelectItem>)}</SelectContent>
                  </Select>
                </div>
                <p className="text-xs text-muted-foreground">
                  Updates still appear in the app at once; the phone buzzes in the morning. Urgent alerts always go out. Same start and end turns this off.
                </p>
              </div>
              <div className="space-y-2">
                <Label>Check complaint deadlines every (minutes)</Label>
                <Input type="number" min={5} max={240} disabled={!isZP} className="w-28" value={settings.sla_interval_minutes ?? ''}
                  onChange={(e) => setDraft({ ...draft, sla_interval_minutes: Number(e.target.value) })} />
              </div>
              {isZP && (
                <div className="flex items-center gap-2">
                  <Button disabled={!draft || saveSettings.isPending} onClick={() => saveSettings.mutate()}>
                    {saveSettings.isPending && <Loader2 className="mr-2 h-4 w-4 animate-spin" />} Save
                  </Button>
                  {draft && <Button variant="ghost" onClick={() => setDraft(null)}>Discard</Button>}
                </div>
              )}
              {settings.updated_by_name && (
                <p className="text-xs text-muted-foreground">Last changed by {settings.updated_by_name} · {when(settings.updated_at)}</p>
              )}
            </CardContent>
          </Card>

          <Card className="lg:col-span-3">
            <CardHeader className="flex flex-row items-center justify-between space-y-0">
              <div>
                <CardTitle className="text-base">Jobs</CardTitle>
                <CardDescription>Runs automatically; you can also run one now.</CardDescription>
              </div>
              <Button size="icon" variant="ghost" onClick={() => qc.invalidateQueries({ queryKey: ['scheduler'] })} aria-label="Refresh">
                <RefreshCw className={cn('h-4 w-4', scheduler.isFetching && 'animate-spin')} />
              </Button>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
                {(Object.keys(JOB_LABEL) as JobRun['job'][]).map((job) => (
                  <div key={job} className="rounded-lg border p-3">
                    <div className="text-sm font-medium">{JOB_LABEL[job]}</div>
                    <div className="mt-1 text-xs text-muted-foreground">Next: {when(overview?.next_runs?.[job])}</div>
                    {isZP && (
                      <Button size="sm" variant="outline" className="mt-2 h-8 w-full" disabled={runNow.isPending} onClick={() => runNow.mutate(job)}>
                        <Play className="mr-1 h-3.5 w-3.5" /> Run now
                      </Button>
                    )}
                  </div>
                ))}
              </div>
              <div className="divide-y rounded-lg border">
                {(overview?.recent_runs || []).slice(0, 12).map((run) => (
                  <div key={run.id} className="flex items-start gap-3 p-3 text-sm">
                    <span className={cn('mt-1.5 h-2 w-2 shrink-0 rounded-full',
                      run.status === 'ok' ? 'bg-success' : run.status === 'error' ? 'bg-destructive' : run.status === 'running' ? 'bg-warning animate-pulse' : 'bg-muted-foreground')} />
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-x-2">
                        <span className="font-medium">{JOB_LABEL[run.job]}</span>
                        {run.trigger === 'manual' && <Badge variant="outline" className="h-5 text-[10px]">manual</Badge>}
                      </div>
                      <div className={cn('truncate text-xs', run.status === 'error' ? 'text-destructive' : 'text-muted-foreground')}>{summariseRun(run)}</div>
                    </div>
                    <span className="shrink-0 text-xs text-muted-foreground">{when(run.started_at)}</span>
                  </div>
                ))}
                {!overview?.recent_runs?.length && <div className="p-6 text-center text-sm text-muted-foreground">No runs yet. Is the scheduler running?</div>}
              </div>
            </CardContent>
          </Card>
        </TabsContent>
      </Tabs>

      {converting && <ConvertDialog key={converting.id} lead={converting} syncMinutes={syncMinutes} onClose={() => setConverting(null)} />}
      <AddFeedDialog open={addingFeed} onClose={() => setAddingFeed(false)} />
    </div>
  );
}
