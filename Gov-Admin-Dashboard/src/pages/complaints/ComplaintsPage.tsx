import { useEffect, useMemo, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { AnimatePresence, motion } from 'framer-motion';
import {
  AlertTriangle, ArrowUpRight, CheckCircle2, ChevronRight, Clock, Copy, Hammer, ImageIcon, Inbox, Loader2, MapPin, Phone, RefreshCw,
  RotateCcw, Search, ShieldAlert, Sparkles, Star, Timer, Users,
} from 'lucide-react';
import { toast } from 'sonner';
import { FilePreview } from '@/components/FilePreview';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from '@/components/ui/sheet';
import { Textarea } from '@/components/ui/textarea';
import { escalateComplaint, resolveComplaint } from '@/lib/api';
import { ComplaintRecord, setComplaintStatus, updateComplaintTriage } from '@/lib/adminApi';
import { useComplaintRecords } from '@/lib/insights';
import { cn } from '@/lib/utils';

interface ComplaintsPageProps {
  type: 'gram_panchayat' | 'zilla_parishad';
}

const CATEGORY: Record<string, string> = {
  water_supply: 'Water supply', sanitation: 'Sanitation', electricity: 'Electricity', roads: 'Roads', healthcare: 'Healthcare',
  education: 'Education', agriculture: 'Agriculture', public_safety: 'Public safety', welfare_schemes: 'Welfare schemes',
  land_disputes: 'Land disputes',
};
const STATUS_UI: Record<ComplaintRecord['status'], { label: string; cls: string }> = {
  pending: { label: 'New', cls: 'status-pending' },
  in_progress: { label: 'In progress', cls: 'status-in-progress' },
  resolved: { label: 'Resolved', cls: 'status-resolved' },
  escalated: { label: 'Escalated', cls: 'status-escalated' },
};
const PRIORITY_UI: Record<string, string> = {
  critical: 'bg-destructive text-destructive-foreground',
  high: 'bg-warning text-warning-foreground',
  medium: 'bg-primary/10 text-primary',
  low: 'bg-muted text-muted-foreground',
};
const PRIORITY_RANK: Record<string, number> = { critical: 0, high: 1, medium: 2, low: 3 };

const HOUR = 3600_000;
const span = (ms: number) => {
  const h = Math.round(ms / HOUR);
  if (h < 1) return `${Math.max(1, Math.round(ms / 60000))} min`;
  if (h < 48) return `${h} h`;
  return `${Math.round(h / 24)} days`;
};
const fmt = (iso: string) => new Date(iso).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });

const isOpen = (c: ComplaintRecord) => c.status !== 'resolved';
const isOverdue = (c: ComplaintRecord, now: number) => isOpen(c) && !!c.due_at && new Date(c.due_at).getTime() < now;

function DeadlineChip({ c, now }: { c: ComplaintRecord; now: number }) {
  if (c.status === 'resolved') {
    if (!c.resolved_at || !c.due_at) return null;
    const late = new Date(c.resolved_at) > new Date(c.due_at);
    return <span className={cn('text-xs', late ? 'text-warning' : 'text-success')}>{late ? 'Resolved late' : 'Resolved on time'}</span>;
  }
  if (!c.due_at) return null;
  const ms = new Date(c.due_at).getTime() - now;
  if (ms < 0) return <span className="inline-flex items-center gap-1 text-xs font-medium text-destructive"><AlertTriangle className="h-3 w-3" /> Overdue {span(-ms)}</span>;
  if (ms < 24 * HOUR) return <span className="inline-flex items-center gap-1 text-xs font-medium text-warning"><Timer className="h-3 w-3" /> Due in {span(ms)}</span>;
  return <span className="text-xs text-muted-foreground">Due {new Date(c.due_at).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })}</span>;
}

const Stars = ({ n, size = 'h-3.5 w-3.5' }: { n: number; size?: string }) => (
  <span className="inline-flex" aria-label={`${n} of 5 stars`}>
    {[1, 2, 3, 4, 5].map((i) => <Star key={i} className={cn(size, i <= n ? 'fill-warning text-warning' : 'text-muted-foreground/30')} />)}
  </span>
);

// ---------------------------------------------------------------- detail drawer
function ComplaintSheet({ c, type, onClose, onOpen }: {
  c: ComplaintRecord | null; type: ComplaintsPageProps['type']; onClose: () => void; onOpen: (id: string) => void;
}) {
  const qc = useQueryClient();
  const [note, setNote] = useState('');
  const [hideSuggestion, setHideSuggestion] = useState(false);
  const [photo, setPhoto] = useState<number | null>(null); // which photo is open large
  useEffect(() => { setNote(''); setHideSuggestion(false); setPhoto(null); }, [c?.id]);
  const triage = useMutation({
    mutationFn: (patch: Partial<Pick<ComplaintRecord, 'category' | 'priority'>>) => updateComplaintTriage(c!.id, patch),
    onSuccess: (_d, patch) => {
      toast.success(patch.category ? 'Category updated. The suggestion model learns from this.' : 'Priority changed. The deadline moved with it.');
      qc.invalidateQueries({ queryKey: ['complaint-records'] });
    },
    onError: (e: Error) => toast.error(e.message),
  });

  const done = (msg: string) => () => {
    toast.success(msg);
    qc.invalidateQueries({ queryKey: ['complaint-records'] });
    qc.invalidateQueries({ queryKey: ['complaints'] });
    qc.invalidateQueries({ queryKey: ['dashboard-stats'] });
    onClose();
  };
  const fail = (e: Error) => toast.error(e.message);
  const start = useMutation({ mutationFn: () => setComplaintStatus(c!.id, 'in_progress', note), onSuccess: done('Marked in progress. The citizen has been told.'), onError: fail });
  const resolve = useMutation({ mutationFn: () => resolveComplaint(c!.id, note), onSuccess: done('Resolved. The citizen has been notified and can rate the work.'), onError: fail });
  const escalate = useMutation({ mutationFn: () => escalateComplaint(c!.id, note), onSuccess: done('Escalated to the Zilla Parishad'), onError: fail });
  const busy = start.isPending || resolve.isPending || escalate.isPending || triage.isPending;
  // a Gram Panchayat follows the complaints it escalated (or that missed their deadline) but no longer changes them
  const withZp = !!c && type === 'gram_panchayat' && c.escalated_to === 'zilla_parishad';
  const canAct = !!c && isOpen(c) && !withZp;
  const now = Date.now();
  const suggestCategory = c && !hideSuggestion && canAct && !c.category_confirmed && c.ai_category && c.ai_category !== c.category
    && (c.ai_category_confidence ?? 0) >= 0.45;

  const timeline = c ? [
    { key: 'created', when: c.created_at, title: 'Complaint filed', body: `by ${c.citizen_name}` },
    ...c.history.map((h) => ({
      key: h.id, when: h.timestamp,
      title: h.old_status === h.new_status
        ? (h.changed_by_name ? 'Updated' : 'Automatic update')
        : `${STATUS_UI[h.old_status as ComplaintRecord['status']]?.label ?? h.old_status} → ${STATUS_UI[h.new_status as ComplaintRecord['status']]?.label ?? h.new_status}`,
      body: [h.comments, h.changed_by_name && `by ${h.changed_by_name}`].filter(Boolean).join(' · '),
    })),
  ].sort((a, b) => new Date(a.when).getTime() - new Date(b.when).getTime()) : [];

  return (
    <Sheet open={!!c} onOpenChange={(o) => !o && onClose()}>
      <SheetContent className="w-full overflow-y-auto sm:max-w-xl" onOpenAutoFocus={(e) => e.preventDefault()}>
        {c && (
          <div className="space-y-6">
            <SheetHeader className="space-y-2 text-left">
              <div className="flex flex-wrap items-center gap-2 text-sm">
                <span className="font-mono font-medium text-primary">{c.ticket_number}</span>
                <span className={cn('status-badge', STATUS_UI[c.status].cls)}>{STATUS_UI[c.status].label}</span>
                <Badge className={cn('capitalize', PRIORITY_UI[c.priority])}>{c.priority}</Badge>
                {c.auto_escalated && <Badge variant="outline" className="border-destructive/30 text-destructive">Auto-escalated (missed deadline)</Badge>}
                {c.reports_count > 1 && <Badge variant="outline" className="gap-1"><Users className="h-3 w-3" /> {c.reports_count} citizens</Badge>}
              </div>
              <SheetTitle className="text-xl leading-snug">{c.title}</SheetTitle>
              <SheetDescription className="whitespace-pre-line text-sm text-foreground/80">{c.description}</SheetDescription>
            </SheetHeader>

            {c.ai_reason && (
              <div className="flex gap-3 rounded-lg border border-destructive/25 bg-destructive/5 p-3 text-sm">
                <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-destructive" />
                <div><span className="font-medium text-destructive">Possible danger: </span>{c.ai_reason}.
                  <span className="text-muted-foreground"> Treated as critical so it gets a 24-hour deadline.</span></div>
              </div>
            )}
            {c.duplicate_of && (
              <div className="flex flex-wrap items-center gap-x-3 gap-y-1 rounded-lg border bg-muted/40 p-3 text-sm">
                <Copy className="h-4 w-4 shrink-0 text-muted-foreground" />
                <span className="flex-1">Same problem as <span className="font-mono font-medium">{c.duplicate_of_ticket}</span>. Resolving that one closes this too and tells this citizen.</span>
                <Button size="sm" variant="ghost" className="h-7 px-2 text-primary" onClick={() => onOpen(c.duplicate_of!)}>Open it</Button>
              </div>
            )}
            <AnimatePresence initial={false}>
              {suggestCategory && (
                <motion.div initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: 'auto' }} exit={{ opacity: 0, height: 0 }} className="overflow-hidden">
                  <div className="flex flex-wrap items-center gap-x-3 gap-y-2 rounded-lg border border-primary/20 bg-primary/5 p-3 text-sm">
                    <Sparkles className="h-4 w-4 shrink-0 text-primary" />
                    <span className="flex-1">
                      Reads like <span className="font-medium">{CATEGORY[c.ai_category] ?? c.ai_category}</span>
                      <span className="text-muted-foreground"> ({Math.round((c.ai_category_confidence ?? 0) * 100)}% sure). The citizen chose {CATEGORY[c.category] ?? c.category}.</span>
                    </span>
                    <div className="flex gap-1">
                      <Button size="sm" className="h-8" disabled={busy} onClick={() => triage.mutate({ category: c.ai_category })}>Use it</Button>
                      <Button size="sm" variant="ghost" className="h-8" onClick={() => setHideSuggestion(true)}>Keep</Button>
                    </div>
                  </div>
                </motion.div>
              )}
            </AnimatePresence>

            <dl className="grid grid-cols-2 gap-x-3 gap-y-3 rounded-lg border p-3 text-sm sm:gap-x-4 sm:p-4 [&_dd]:break-words">
              <div><dt className="text-xs text-muted-foreground">Category</dt>
                <dd>{canAct ? (
                  <Select value={c.category} onValueChange={(v) => v !== c.category && triage.mutate({ category: v })} disabled={busy}>
                    <SelectTrigger className="h-8 w-full max-w-[190px]"><SelectValue /></SelectTrigger>
                    <SelectContent>{Object.entries(CATEGORY).map(([id, label]) => <SelectItem key={id} value={id}>{label}</SelectItem>)}</SelectContent>
                  </Select>
                ) : (CATEGORY[c.category] ?? c.category)}</dd></div>
              <div><dt className="text-xs text-muted-foreground">Priority</dt>
                <dd>{canAct ? (
                  <Select value={c.priority} onValueChange={(v) => v !== c.priority && triage.mutate({ priority: v as ComplaintRecord['priority'] })} disabled={busy}>
                    <SelectTrigger className="h-8 w-full max-w-[190px]"><SelectValue><span className="capitalize">{c.priority}</span></SelectValue></SelectTrigger>
                    <SelectContent>
                      {[['critical', '1 day'], ['high', '3 days'], ['medium', '7 days'], ['low', '14 days']].map(([p, d]) => (
                        <SelectItem key={p} value={p}><span className="capitalize">{p}</span> <span className="text-muted-foreground">· {d}</span></SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                ) : <span className="capitalize">{c.priority}</span>}</dd></div>
              <div><dt className="text-xs text-muted-foreground">Place</dt><dd className="flex items-center gap-1"><MapPin className="h-3.5 w-3.5 text-muted-foreground" />{c.location_name}</dd></div>
              <div><dt className="text-xs text-muted-foreground">Citizen</dt><dd>{c.citizen_name}</dd></div>
              <div><dt className="text-xs text-muted-foreground">Phone</dt>
                <dd>{c.citizen_phone ? <a href={`tel:${c.citizen_phone}`} className="inline-flex items-center gap-1 text-primary hover:underline"><Phone className="h-3.5 w-3.5" />{c.citizen_phone}</a> : '—'}</dd></div>
              <div><dt className="text-xs text-muted-foreground">Filed</dt><dd>{fmt(c.created_at)}</dd></div>
              <div><dt className="text-xs text-muted-foreground">Deadline</dt><dd>{c.due_at ? fmt(c.due_at) : '—'} <div><DeadlineChip c={c} now={now} /></div></dd></div>
              {c.reopened_count > 0 && (
                <div className="col-span-2 flex items-center gap-1.5 text-warning"><RotateCcw className="h-3.5 w-3.5" /> Reopened {c.reopened_count} time{c.reopened_count > 1 ? 's' : ''} by the citizen</div>
              )}
            </dl>

            {c.reports_count > 1 && (
              <section>
                <h4 className="mb-2 flex items-center gap-1.5 text-sm font-medium"><Users className="h-4 w-4" /> Reported by {c.reports_count} citizens</h4>
                <p className="mb-2 text-xs text-muted-foreground">
                  Resolving this complaint resolves the repeats below and notifies everyone who reported it.
                  {c.supporters_count > 0 && ` ${c.supporters_count} more tapped "This affects me too" in the app.`}
                </p>
                {c.repeat_reports.length > 0 && (
                  <ul className="divide-y rounded-lg border text-sm">
                    {c.repeat_reports.map((r) => (
                      <li key={r.id}>
                        <button type="button" onClick={() => onOpen(r.id)} className="flex w-full items-center gap-3 px-3 py-2 text-left hover:bg-muted/40">
                          <span className="font-mono text-xs text-primary">{r.ticket_number}</span>
                          <span className="flex-1 truncate">{r.citizen_name}</span>
                          <span className="text-xs text-muted-foreground">{fmt(r.created_at)}</span>
                        </button>
                      </li>
                    ))}
                  </ul>
                )}
              </section>
            )}

            {c.attachments.length > 0 && (
              <section>
                <h4 className="mb-2 flex items-center gap-1.5 text-sm font-medium"><ImageIcon className="h-4 w-4" /> Photos from the citizen</h4>
                <div className="grid grid-cols-3 gap-2">
                  {c.attachments.map((a, i) => (
                    <button key={a.id} type="button" onClick={() => setPhoto(i)} aria-label={`Open photo ${i + 1}`}
                      className="group block aspect-square overflow-hidden rounded-lg border bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
                      {a.file_type?.startsWith('image') || /\.(jpe?g|png|webp|gif)$/i.test(a.file)
                        ? <img src={a.file} alt={`Complaint photo ${i + 1}`} loading="lazy" className="h-full w-full object-cover transition-transform duration-300 group-hover:scale-105" />
                        : <div className="flex h-full items-center justify-center text-xs text-muted-foreground">Open file</div>}
                    </button>
                  ))}
                </div>
                <FilePreview open={photo !== null} start={photo ?? 0} onClose={() => setPhoto(null)}
                  title={`${c.ticket_number} · photos from ${c.citizen_name}`}
                  files={c.attachments.map((a, i) => ({ url: a.file, type: a.file_type, name: `Photo ${i + 1}` }))} />
              </section>
            )}

            <section>
              <h4 className="mb-3 text-sm font-medium">What happened so far</h4>
              <ol className="relative space-y-4 border-l pl-5">
                {timeline.map((t, i) => (
                  <motion.li key={t.key} initial={{ opacity: 0, x: -6 }} animate={{ opacity: 1, x: 0, transition: { delay: i * 0.05 } }} className="relative">
                    <span className="absolute -left-[26px] top-1 h-2.5 w-2.5 rounded-full border-2 border-card bg-primary" />
                    <div className="text-sm font-medium">{t.title}</div>
                    {t.body && <div className="text-xs text-muted-foreground">{t.body}</div>}
                    <div className="text-[11px] text-muted-foreground">{fmt(t.when)}</div>
                  </motion.li>
                ))}
              </ol>
            </section>

            {c.resolution_notes && (
              <div className="rounded-lg border border-success/20 bg-success/5 p-4">
                <h5 className="mb-1 flex items-center gap-1.5 text-sm font-medium text-success"><CheckCircle2 className="h-4 w-4" /> Resolution</h5>
                <p className="text-sm">{c.resolution_notes}</p>
              </div>
            )}
            {c.escalation_reason && c.escalated_to && (
              <div className="rounded-lg border border-destructive/20 bg-destructive/5 p-4">
                <h5 className="mb-1 flex items-center gap-1.5 text-sm font-medium text-destructive"><ArrowUpRight className="h-4 w-4" /> Escalated to Zilla Parishad</h5>
                <p className="text-sm">{c.escalation_reason}</p>
              </div>
            )}
            {c.feedback_rating && (
              <div className="rounded-lg border p-4">
                <h5 className="mb-1 text-sm font-medium">Citizen's rating</h5>
                <Stars n={c.feedback_rating} size="h-4 w-4" />
                {c.feedback_text && <p className="mt-1 text-sm text-muted-foreground">“{c.feedback_text}”</p>}
              </div>
            )}

            {withZp && isOpen(c) && (
              <div className="flex gap-3 rounded-lg border border-primary/20 bg-primary/5 p-3 text-sm">
                <ArrowUpRight className="mt-0.5 h-4 w-4 shrink-0 text-primary" />
                <div><span className="font-medium">With the Zilla Parishad now.</span>
                  <span className="text-muted-foreground"> You can follow it here; the district office handles it and the citizen is told of every change.</span></div>
              </div>
            )}
            {canAct && (
              <section className="space-y-3 border-t pt-5">
                <Label htmlFor="note">Note for the citizen</Label>
                <Textarea id="note" rows={3} value={note} onChange={(e) => setNote(e.target.value)}
                  placeholder="What was done, or why it is being escalated. The citizen sees this in the app." />
                {/* phones: the actions share the width evenly */}
                <div className="flex flex-wrap gap-2 [&>button]:flex-1 sm:[&>button]:flex-none">
                  {c.status !== 'in_progress' && (
                    <Button variant="outline" disabled={busy} onClick={() => start.mutate()}>
                      {start.isPending ? <Loader2 className="mr-2 h-4 w-4 animate-spin" /> : <Hammer className="mr-2 h-4 w-4" />} Start work
                    </Button>
                  )}
                  <Button className="bg-success text-success-foreground hover:bg-success/90" disabled={busy || !note.trim()} onClick={() => resolve.mutate()}>
                    {resolve.isPending ? <Loader2 className="mr-2 h-4 w-4 animate-spin" /> : <CheckCircle2 className="mr-2 h-4 w-4" />} Mark resolved
                  </Button>
                  {type === 'gram_panchayat' && c.status !== 'escalated' && (
                    <Button variant="outline" className="border-destructive/40 text-destructive hover:bg-destructive hover:text-destructive-foreground"
                      disabled={busy || !note.trim()} onClick={() => escalate.mutate()}>
                      <ArrowUpRight className="mr-2 h-4 w-4" /> Escalate to ZP
                    </Button>
                  )}
                </div>
                {!note.trim() && <p className="text-xs text-muted-foreground">Write a note to resolve or escalate.</p>}
              </section>
            )}
          </div>
        )}
      </SheetContent>
    </Sheet>
  );
}

// ---------------------------------------------------------------- page
type View = 'open' | 'overdue' | 'resolved' | 'all';

export function ComplaintsPage({ type }: ComplaintsPageProps) {
  const [params, setParams] = useSearchParams();
  const [view, setView] = useState<View>(() => (['open', 'overdue', 'resolved', 'all'].includes(params.get('view') || '') ? params.get('view') as View : 'open'));
  const [search, setSearch] = useState('');
  const [category, setCategory] = useState('all');
  const [priority, setPriority] = useState('all');
  const [now, setNow] = useState(Date.now());

  const { data: complaints = [], isLoading, isError, refetch, isFetching } = useComplaintRecords('own');
  useEffect(() => { const t = setInterval(() => setNow(Date.now()), 60_000); return () => clearInterval(t); }, []);

  const openId = params.get('open');
  const selected = openId ? complaints.find((c) => c.id === openId) || null : null;
  const openComplaint = (id: string | null) => {
    const next = new URLSearchParams(params);
    if (id) next.set('open', id); else next.delete('open');
    setParams(next, { replace: !id });
  };

  const stats = useMemo(() => {
    const monthAgo = now - 30 * 24 * HOUR;
    const rated = complaints.filter((c) => c.feedback_rating);
    return {
      open: complaints.filter(isOpen).length,
      overdue: complaints.filter((c) => isOverdue(c, now)).length,
      resolved30: complaints.filter((c) => c.resolved_at && new Date(c.resolved_at).getTime() > monthAgo).length,
      rating: rated.length ? rated.reduce((n, c) => n + (c.feedback_rating || 0), 0) / rated.length : null,
      ratedCount: rated.length,
    };
  }, [complaints, now]);

  const shown = useMemo(() => {
    const q = search.trim().toLowerCase();
    const list = complaints.filter((c) => {
      if (view === 'open' && !isOpen(c)) return false;
      if (view === 'overdue' && !isOverdue(c, now)) return false;
      if (view === 'resolved' && c.status !== 'resolved') return false;
      if (category !== 'all' && c.category !== category) return false;
      if (priority !== 'all' && c.priority !== priority) return false;
      return !q || [c.ticket_number, c.title, c.citizen_name, c.location_name, c.description].some((v) => v?.toLowerCase().includes(q));
    });
    // open work: most urgent first; finished work: newest first
    if (view === 'open' || view === 'overdue') {
      return list.sort((a, b) => (a.due_at ? new Date(a.due_at).getTime() : Infinity) - (b.due_at ? new Date(b.due_at).getTime() : Infinity)
        || PRIORITY_RANK[a.priority] - PRIORITY_RANK[b.priority]);
    }
    return list.sort((a, b) => new Date(b.resolved_at || b.created_at).getTime() - new Date(a.resolved_at || a.created_at).getTime());
  }, [complaints, view, search, category, priority, now]);

  const views: { id: View; label: string; count?: number }[] = [
    { id: 'open', label: 'Open', count: stats.open },
    { id: 'overdue', label: 'Overdue', count: stats.overdue },
    { id: 'resolved', label: 'Resolved' },
    { id: 'all', label: 'All' },
  ];

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h2 className="text-2xl font-bold">Complaints</h2>
          <p className="text-muted-foreground">
            {type === 'gram_panchayat' ? 'Complaints from your village. Each has a deadline set by its priority.' : 'City complaints and those escalated by Gram Panchayats.'}
          </p>
        </div>
        <Button variant="outline" size="sm" onClick={() => refetch()} disabled={isFetching} className="self-start sm:self-auto">
          <RefreshCw className={cn('mr-2 h-4 w-4', isFetching && 'animate-spin')} /> Refresh
        </Button>
      </div>

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        {[
          { label: 'Open', value: stats.open, icon: Inbox, tone: 'bg-primary/10 text-primary' },
          { label: 'Past deadline', value: stats.overdue, icon: AlertTriangle, tone: 'bg-destructive/10 text-destructive' },
          { label: 'Resolved in 30 days', value: stats.resolved30, icon: CheckCircle2, tone: 'bg-success/10 text-success' },
          { label: stats.ratedCount ? `Citizen rating (${stats.ratedCount})` : 'Citizen rating', value: stats.rating ? stats.rating.toFixed(1) : '—', icon: Star, tone: 'bg-warning/10 text-warning' },
        ].map((s, i) => (
          <motion.div key={s.label} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0, transition: { delay: i * 0.05 } }}
            className="flex items-center gap-2.5 rounded-xl border bg-card p-3 shadow-sm sm:gap-3 sm:p-4">
            <div className={cn('flex h-9 w-9 shrink-0 items-center justify-center rounded-lg sm:h-10 sm:w-10', s.tone)}><s.icon className="h-4 w-4 sm:h-5 sm:w-5" /></div>
            <div className="min-w-0">
              <div className="text-xl font-semibold leading-none">{isLoading ? '–' : s.value}</div>
              <div className="mt-1 text-xs text-muted-foreground">{s.label}</div>
            </div>
          </motion.div>
        ))}
      </div>

      <Card>
        <CardContent className="flex flex-col gap-3 p-4 lg:flex-row lg:items-center">
          <div className="flex gap-1 overflow-x-auto rounded-lg bg-muted p-1">
            {views.map((v) => (
              <button key={v.id} type="button" onClick={() => setView(v.id)}
                className={cn('relative whitespace-nowrap rounded-md px-3 py-1.5 text-sm font-medium transition-colors',
                  view === v.id ? 'text-foreground' : 'text-muted-foreground hover:text-foreground')}>
                {view === v.id && <motion.span layoutId="complaint-view" className="absolute inset-0 rounded-md bg-card shadow-sm" />}
                <span className="relative">{v.label}{v.count ? <span className={cn('ml-1.5 text-xs', v.id === 'overdue' && 'text-destructive')}>{v.count}</span> : null}</span>
              </button>
            ))}
          </div>
          <div className="relative flex-1">
            <Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
            <Input className="pl-9" placeholder="Ticket, title, citizen or place" value={search} onChange={(e) => setSearch(e.target.value)} />
          </div>
          <div className="grid grid-cols-2 gap-3 lg:flex">
            <Select value={category} onValueChange={setCategory}>
              <SelectTrigger className="lg:w-[170px]"><SelectValue /></SelectTrigger>
              <SelectContent>
                <SelectItem value="all">All categories</SelectItem>
                {Object.entries(CATEGORY).map(([id, label]) => <SelectItem key={id} value={id}>{label}</SelectItem>)}
              </SelectContent>
            </Select>
            <Select value={priority} onValueChange={setPriority}>
              <SelectTrigger className="lg:w-[140px]"><SelectValue /></SelectTrigger>
              <SelectContent>
                <SelectItem value="all">Any priority</SelectItem>
                {['critical', 'high', 'medium', 'low'].map((p) => <SelectItem key={p} value={p} className="capitalize">{p}</SelectItem>)}
              </SelectContent>
            </Select>
          </div>
        </CardContent>
      </Card>

      {isLoading ? (
        <div className="space-y-2">{[0, 1, 2, 3].map((i) => <div key={i} className="h-20 animate-pulse rounded-xl bg-muted" />)}</div>
      ) : isError ? (
        <Card><CardContent className="py-12 text-center">
          <p className="text-sm text-destructive">Could not load complaints.</p>
          <Button variant="outline" size="sm" className="mt-3" onClick={() => refetch()}>Try again</Button>
        </CardContent></Card>
      ) : shown.length === 0 ? (
        <Card><CardContent className="py-14 text-center text-muted-foreground">
          <CheckCircle2 className="mx-auto mb-3 h-10 w-10 text-success/60" />
          {view === 'overdue' ? 'Nothing is past its deadline.' : view === 'open' && !search ? 'No open complaints. All caught up.' : 'No complaints match these filters.'}
        </CardContent></Card>
      ) : (
        <Card className="overflow-hidden">
          <div className="hidden grid-cols-[110px_minmax(0,1fr)_150px_110px_150px_24px] gap-4 border-b bg-muted/40 px-4 py-2.5 text-xs font-medium text-muted-foreground md:grid">
            <span>Ticket</span><span>Complaint</span><span>Place</span><span>Status</span><span>Deadline</span><span />
          </div>
          <ul className="divide-y">
            <AnimatePresence initial={false}>
              {shown.map((c, i) => (
                <motion.li key={c.id} layout initial={{ opacity: 0 }} animate={{ opacity: 1, transition: { delay: Math.min(i * 0.02, 0.25) } }} exit={{ opacity: 0 }}>
                  <button type="button" onClick={() => openComplaint(c.id)}
                    className={cn('grid w-full gap-x-4 gap-y-1.5 px-4 py-3.5 text-left transition-colors hover:bg-muted/40 focus-visible:bg-muted/40 focus-visible:outline-none',
                      'grid-cols-[minmax(0,1fr)_auto] md:grid-cols-[110px_minmax(0,1fr)_150px_110px_150px_24px] md:items-center',
                      isOverdue(c, now) && 'border-l-2 border-l-destructive')}>
                    <span className="order-1 font-mono text-xs font-medium text-primary md:order-none">{c.ticket_number}</span>
                    <span className="order-3 col-span-2 min-w-0 md:order-none md:col-span-1">
                      <span className="flex items-center gap-2">
                        <span className="truncate text-sm font-medium">{c.title}</span>
                        {(c.priority === 'critical' || c.priority === 'high') && (
                          <Badge className={cn('h-5 shrink-0 px-1.5 text-[10px] capitalize', PRIORITY_UI[c.priority])}>{c.priority}</Badge>
                        )}
                      </span>
                      <span className="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-xs text-muted-foreground">
                        <span>{CATEGORY[c.category] ?? c.category}</span>
                        {/* the place has its own column from md up */}
                        <span className="inline-flex min-w-0 items-center gap-0.5 md:hidden"><MapPin className="h-3 w-3 shrink-0" /><span className="truncate">{c.location_name}</span></span>
                        {c.reports_count > 1 && <span className="inline-flex items-center gap-0.5 font-medium text-foreground/80"><Users className="h-3 w-3" />{c.reports_count} reports</span>}
                        {c.duplicate_of_ticket && <span className="inline-flex items-center gap-0.5"><Copy className="h-3 w-3" />repeat of {c.duplicate_of_ticket}</span>}
                        {c.ai_reason && <span className="inline-flex items-center gap-0.5 text-destructive"><ShieldAlert className="h-3 w-3" />danger</span>}
                        {c.attachments.length > 0 && <span className="inline-flex items-center gap-0.5"><ImageIcon className="h-3 w-3" />{c.attachments.length}</span>}
                        {c.reopened_count > 0 && <span className="inline-flex items-center gap-0.5 text-warning"><RotateCcw className="h-3 w-3" />reopened</span>}
                        {c.feedback_rating ? <Stars n={c.feedback_rating} size="h-3 w-3" /> : null}
                      </span>
                    </span>
                    <span className="order-4 hidden items-center gap-1 truncate text-sm text-muted-foreground md:order-none md:flex"><MapPin className="h-3 w-3 shrink-0" />{c.location_name}</span>
                    <span className="order-2 justify-self-end md:order-none md:justify-self-start"><span className={cn('status-badge', STATUS_UI[c.status].cls)}>{STATUS_UI[c.status].label}</span></span>
                    <span className="order-5 col-span-2 md:order-none md:col-span-1"><DeadlineChip c={c} now={now} /></span>
                    <ChevronRight className="hidden h-4 w-4 text-muted-foreground md:block" />
                  </button>
                </motion.li>
              ))}
            </AnimatePresence>
          </ul>
        </Card>
      )}

      <ComplaintSheet c={selected} type={type} onClose={() => openComplaint(null)} onOpen={openComplaint} />
      {openId && !selected && !isLoading && (
        <p className="flex items-center gap-1.5 text-xs text-muted-foreground"><Clock className="h-3 w-3" /> That complaint is not in your list (it may belong to another office).</p>
      )}
    </div>
  );
}
