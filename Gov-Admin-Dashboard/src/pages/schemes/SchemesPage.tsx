import { useEffect, useMemo, useState } from 'react';
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { motion } from 'framer-motion';
import {
  BadgeCheck, CalendarClock, ChevronLeft, ChevronRight, ExternalLink, FileText, Landmark, Loader2, Pencil, Plus, Search,
  ShieldAlert, Sparkles, UserCog,
} from 'lucide-react';
import { toast } from 'sonner';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from '@/components/ui/sheet';
import { CriteriaChips, SchemeFormDialog } from '@/components/schemes/SchemeFormDialog';
import { emptyScheme, SCHEME_CATEGORIES, SchemeFormValues } from '@/components/schemes/schemeForm';
import { AdminScheme, countSchemes, createScheme, searchSchemes, setSchemeVerified, updateScheme } from '@/lib/adminApi';
import { cn } from '@/lib/utils';

interface SchemesPageProps {
  type: 'gram_panchayat' | 'zilla_parishad';
}

const PAGE = 20;
const SOURCE_LABEL: Record<AdminScheme['source'], string> = {
  manual: 'Added by officials', feed: 'From Scheme Watch', myscheme_community: 'Imported',
};

const fmtDate = (iso?: string | null) => (iso ? new Date(iso).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' }) : '');

const toForm = (s: AdminScheme): SchemeFormValues => ({
  name: s.name, description: s.description, eligibility: s.eligibility, benefits: s.benefits, department: s.department || 'General',
  ministry: s.ministry || '', state: s.state || '', application_process: s.application_process || '',
  deadline: s.application_deadline ? s.application_deadline.slice(0, 10) : '', source_url: s.source_url || '',
  docs: (s.required_documents || []).map((d) => d.document_name).join('\n'),
});

function DeadlineBadge({ s }: { s: AdminScheme }) {
  if (s.status === 'closed') return <Badge variant="outline" className="font-normal text-muted-foreground">Closed</Badge>;
  if (!s.application_deadline) return null;
  const days = Math.ceil((new Date(s.application_deadline).getTime() - Date.now()) / 86400_000);
  if (days < 0) return <Badge variant="outline" className="font-normal text-muted-foreground">Last date passed</Badge>;
  return (
    <Badge variant="outline" className={cn('gap-1 font-normal', days <= 14 && 'border-warning/40 text-warning')}>
      <CalendarClock className="h-3 w-3" /> {days <= 14 ? `${days} days left` : `Till ${fmtDate(s.application_deadline)}`}
    </Badge>
  );
}

// ---------------------------------------------------------------- detail drawer
function SchemeSheet({ scheme, onClose, onEdit, onNext }: {
  scheme: AdminScheme | null; onClose: () => void; onEdit: (s: AdminScheme) => void; onNext: (() => void) | null;
}) {
  const qc = useQueryClient();
  const refresh = () => { qc.invalidateQueries({ queryKey: ['admin-schemes'] }); qc.invalidateQueries({ queryKey: ['scheme-counts'] }); };
  const verify = useMutation({
    mutationFn: ({ v }: { v: boolean; next?: boolean }) => setSchemeVerified(scheme!.id, v),
    onSuccess: (_d, { v, next }) => {
      refresh();
      toast.success(v ? 'Marked as verified' : 'Marked as not verified');
      if (next && onNext) onNext();
    },
    onError: (e: Error) => toast.error(e.message),
  });
  const toggleStatus = useMutation({
    mutationFn: () => updateScheme(scheme!.id, { status: scheme!.status === 'closed' ? 'active' : 'closed' }),
    onSuccess: (s) => { refresh(); toast.success(s.status === 'closed' ? 'Applications closed. Citizens no longer see it.' : 'Scheme reopened'); onClose(); },
    onError: (e: Error) => toast.error(e.message),
  });

  const s = scheme;
  return (
    <Sheet open={!!s} onOpenChange={(o) => !o && onClose()}>
      <SheetContent className="flex w-full flex-col gap-0 p-0 sm:max-w-xl">
        {s && (
          <>
            <div className="flex-1 space-y-5 overflow-y-auto p-4 sm:p-6">
              <SheetHeader className="space-y-2 text-left">
                <div className="flex flex-wrap items-center gap-2">
                  {s.verified
                    ? <Badge className="gap-1 bg-success/10 text-success hover:bg-success/10"><BadgeCheck className="h-3.5 w-3.5" /> Verified</Badge>
                    : <Badge className="gap-1 bg-warning/10 text-warning hover:bg-warning/10"><ShieldAlert className="h-3.5 w-3.5" /> Not verified yet</Badge>}
                  <Badge variant="outline" className="font-normal">{s.department}</Badge>
                  <Badge variant="outline" className="font-normal">{s.state || 'All India'}</Badge>
                  <DeadlineBadge s={s} />
                </div>
                <SheetTitle className="text-xl leading-snug">{s.name}</SheetTitle>
                <SheetDescription className="flex items-center gap-1.5"><Landmark className="h-3.5 w-3.5" /> {s.ministry || 'Ministry not given'} · {SOURCE_LABEL[s.source]}</SheetDescription>
              </SheetHeader>

              <section className="rounded-lg bg-muted/50 p-3">
                <div className="mb-1.5 flex items-center gap-1.5 text-xs font-medium text-muted-foreground"><Sparkles className="h-3.5 w-3.5 text-accent" /> Citizens are matched on</div>
                <CriteriaChips criteria={s.criteria} />
              </section>

              {[
                ['About', s.description],
                ['Who can apply', s.eligibility],
                ['Benefits', s.benefits],
                ['Not eligible', s.exclusions],
                ['How to apply', s.application_process],
              ].filter(([, v]) => v).map(([title, text]) => (
                <section key={title}>
                  <h4 className="mb-1 text-sm font-medium">{title}</h4>
                  <p className="whitespace-pre-line text-sm text-muted-foreground">{text}</p>
                </section>
              ))}

              {s.required_documents?.length > 0 && (
                <section>
                  <h4 className="mb-1.5 text-sm font-medium">Documents needed</h4>
                  <ul className="space-y-1">
                    {s.required_documents.map((d) => (
                      <li key={d.document_name} className="flex items-start gap-2 text-sm text-muted-foreground"><FileText className="mt-0.5 h-3.5 w-3.5 shrink-0" />{d.document_name}</li>
                    ))}
                  </ul>
                </section>
              )}

              {s.source_url && (
                <a href={s.source_url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-sm text-primary hover:underline">
                  <ExternalLink className="h-3.5 w-3.5" /> Official page
                </a>
              )}
            </div>

            <div className="flex flex-wrap gap-2 border-t bg-card p-3 pb-[max(0.75rem,env(safe-area-inset-bottom))] sm:p-4">
              {!s.verified ? (
                <>
                  <Button className="bg-success text-success-foreground hover:bg-success/90" disabled={verify.isPending} onClick={() => verify.mutate({ v: true })}>
                    <BadgeCheck className="mr-2 h-4 w-4" /> Looks correct
                  </Button>
                  {onNext && (
                    <Button variant="outline" disabled={verify.isPending} onClick={() => verify.mutate({ v: true, next: true })}>
                      Correct, next <ChevronRight className="ml-1 h-4 w-4" />
                    </Button>
                  )}
                </>
              ) : (
                <Button variant="outline" disabled={verify.isPending} onClick={() => verify.mutate({ v: false })}>Mark not verified</Button>
              )}
              <Button variant="outline" onClick={() => onEdit(s)}><Pencil className="mr-2 h-4 w-4" /> Edit</Button>
              <Button variant="ghost" className={cn('ml-auto', s.status !== 'closed' && 'text-destructive hover:bg-destructive/10 hover:text-destructive')}
                disabled={toggleStatus.isPending} onClick={() => toggleStatus.mutate()}>
                {toggleStatus.isPending && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
                {s.status === 'closed' ? 'Reopen' : 'Close applications'}
              </Button>
            </div>
          </>
        )}
      </SheetContent>
    </Sheet>
  );
}

// ---------------------------------------------------------------- page
export default function SchemesPage(_props: SchemesPageProps) {
  const qc = useQueryClient();
  const [search, setSearch] = useState('');
  const [q, setQ] = useState('');
  const [region, setRegion] = useState('Maharashtra');
  const [category, setCategory] = useState('all');
  const [review, setReview] = useState<'all' | 'false' | 'true'>('all');
  const [source, setSource] = useState('all');
  const [status, setStatus] = useState('active');
  const [page, setPage] = useState(1);
  const [openId, setOpenId] = useState<string | null>(null);
  const [form, setForm] = useState<{ mode: 'add' } | { mode: 'edit'; scheme: AdminScheme } | null>(null);

  useEffect(() => { const t = setTimeout(() => setQ(search.trim()), 350); return () => clearTimeout(t); }, [search]);
  useEffect(() => setPage(1), [q, region, category, review, source, status]);

  const params = {
    search: q || undefined, region: region || undefined, department: category === 'all' ? undefined : category,
    verified: review === 'all' ? undefined : review, source: source === 'all' ? undefined : source,
    status: status === 'all' ? undefined : status, page, page_size: PAGE, ordering: '-updated_at',
  };
  const list = useQuery({ queryKey: ['admin-schemes', params], queryFn: () => searchSchemes(params), placeholderData: keepPreviousData });

  const counts = useQuery({
    queryKey: ['scheme-counts', region],
    queryFn: async () => {
      const r = region || undefined;
      const [total, verified, manual, feed] = await Promise.all([
        countSchemes({ region: r, status: 'active' }), countSchemes({ region: r, status: 'active', verified: 'true' }),
        countSchemes({ region: r, source: 'manual' }), countSchemes({ region: r, source: 'feed' }),
      ]);
      return { total, verified, unverified: total - verified, ours: manual + feed };
    },
  });

  const rows = useMemo(() => list.data?.results || [], [list.data]);
  const total = list.data?.count ?? 0;
  const pages = Math.max(1, Math.ceil(total / PAGE));
  const openScheme = rows.find((s) => s.id === openId) || null;
  const nextUnverified = useMemo(() => {
    const i = rows.findIndex((s) => s.id === openId);
    return rows.slice(i + 1).find((s) => !s.verified) || null;
  }, [rows, openId]);

  const afterSave = (msg: string) => () => {
    toast.success(msg);
    qc.invalidateQueries({ queryKey: ['admin-schemes'] });
    qc.invalidateQueries({ queryKey: ['scheme-counts'] });
    setForm(null);
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h2 className="text-2xl font-bold">Schemes</h2>
          <p className="text-muted-foreground">What citizens see in the app. Check imported schemes, add new ones, close those that ended.</p>
        </div>
        <Button className="bg-accent text-accent-foreground hover:bg-accent/90" onClick={() => setForm({ mode: 'add' })}>
          <Plus className="mr-2 h-4 w-4" /> Add scheme
        </Button>
      </div>

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        {[
          { label: 'Open for citizens', value: counts.data?.total, icon: Landmark, tone: 'bg-primary/10 text-primary', onClick: () => { setReview('all'); setSource('all'); setStatus('active'); } },
          { label: 'Verified by officials', value: counts.data?.verified, icon: BadgeCheck, tone: 'bg-success/10 text-success', onClick: () => { setReview('true'); setStatus('active'); } },
          { label: 'Waiting to be checked', value: counts.data?.unverified, icon: ShieldAlert, tone: 'bg-warning/10 text-warning', onClick: () => { setReview('false'); setStatus('active'); } },
          { label: 'Added by officials', value: counts.data?.ours, icon: UserCog, tone: 'bg-accent/10 text-accent', onClick: () => { setSource('manual'); setReview('all'); } },
        ].map((s, i) => (
          <motion.button key={s.label} type="button" onClick={s.onClick} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0, transition: { delay: i * 0.05 } }}
            className="flex items-center gap-2.5 rounded-xl border bg-card p-3 text-left shadow-sm transition-shadow hover:shadow-md sm:gap-3 sm:p-4">
            <div className={cn('flex h-9 w-9 shrink-0 items-center justify-center rounded-lg sm:h-10 sm:w-10', s.tone)}><s.icon className="h-4 w-4 sm:h-5 sm:w-5" /></div>
            <div className="min-w-0">
              <div className="text-xl font-semibold leading-none">{s.value == null ? '–' : s.value.toLocaleString('en-IN')}</div>
              <div className="mt-1 text-xs text-muted-foreground">{s.label}</div>
            </div>
          </motion.button>
        ))}
      </div>

      <Card>
        <CardContent className="flex flex-wrap gap-3 p-4 [&>button]:w-[calc(50%-6px)] sm:[&>button]:w-auto sm:[&>button]:min-w-[130px] [&>button]:gap-2">
          <div className="relative min-w-[200px] basis-full lg:basis-0 lg:flex-1">
            <Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
            <Input className="pl-9" placeholder="Search name, ministry or keyword" value={search} onChange={(e) => setSearch(e.target.value)} />
          </div>
          <Select value={region || 'everywhere'} onValueChange={(v) => setRegion(v === 'everywhere' ? '' : v)}>
            <SelectTrigger><SelectValue /></SelectTrigger>
            <SelectContent>
              <SelectItem value="Maharashtra">Central + Maharashtra</SelectItem>
              <SelectItem value="everywhere">All states</SelectItem>
            </SelectContent>
          </Select>
          <Select value={category} onValueChange={setCategory}>
            <SelectTrigger><SelectValue /></SelectTrigger>
            <SelectContent>
              <SelectItem value="all">All categories</SelectItem>
              {SCHEME_CATEGORIES.map((c) => <SelectItem key={c} value={c}>{c}</SelectItem>)}
            </SelectContent>
          </Select>
          <Select value={review} onValueChange={(v) => setReview(v as typeof review)}>
            <SelectTrigger><SelectValue /></SelectTrigger>
            <SelectContent>
              <SelectItem value="all">Verified or not</SelectItem>
              <SelectItem value="false">Not verified</SelectItem>
              <SelectItem value="true">Verified</SelectItem>
            </SelectContent>
          </Select>
          <Select value={source} onValueChange={setSource}>
            <SelectTrigger><SelectValue /></SelectTrigger>
            <SelectContent>
              <SelectItem value="all">Any source</SelectItem>
              <SelectItem value="manual">Added by officials</SelectItem>
              <SelectItem value="feed">From Scheme Watch</SelectItem>
              <SelectItem value="myscheme_community">Imported</SelectItem>
            </SelectContent>
          </Select>
          <Select value={status} onValueChange={setStatus}>
            <SelectTrigger><SelectValue /></SelectTrigger>
            <SelectContent>
              <SelectItem value="active">Open</SelectItem>
              <SelectItem value="closed">Closed</SelectItem>
              <SelectItem value="all">Open + closed</SelectItem>
            </SelectContent>
          </Select>
        </CardContent>
      </Card>

      {list.isLoading ? (
        <div className="space-y-2">{[0, 1, 2, 3, 4].map((i) => <div key={i} className="h-20 animate-pulse rounded-xl bg-muted" />)}</div>
      ) : list.isError ? (
        <Card><CardContent className="py-12 text-center">
          <p className="text-sm text-destructive">Could not load schemes.</p>
          <Button variant="outline" size="sm" className="mt-3" onClick={() => list.refetch()}>Try again</Button>
        </CardContent></Card>
      ) : rows.length === 0 ? (
        <Card><CardContent className="py-14 text-center text-muted-foreground">No schemes match these filters.</CardContent></Card>
      ) : (
        <Card className={cn('overflow-hidden transition-opacity', list.isPlaceholderData && 'opacity-60')}>
          <ul className="divide-y">
            {rows.map((s, i) => (
              <motion.li key={s.id} initial={{ opacity: 0 }} animate={{ opacity: 1, transition: { delay: Math.min(i * 0.015, 0.2) } }}>
                <button type="button" onClick={() => setOpenId(s.id)}
                  className="flex w-full items-start gap-3 px-4 py-3.5 text-left transition-colors hover:bg-muted/40 focus-visible:bg-muted/40 focus-visible:outline-none">
                  <span className={cn('mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg',
                    s.verified ? 'bg-success/10 text-success' : 'bg-warning/10 text-warning')}>
                    {s.verified ? <BadgeCheck className="h-4 w-4" /> : <ShieldAlert className="h-4 w-4" />}
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="line-clamp-1 text-sm font-medium">{s.name}</span>
                    <span className="mt-0.5 line-clamp-1 text-xs text-muted-foreground">{s.ministry || s.department} · {s.state || 'All India'}</span>
                    <span className="mt-1.5 flex flex-wrap gap-1.5">
                      <Badge variant="secondary" className="font-normal">{s.department}</Badge>
                      {s.source !== 'myscheme_community' && <Badge variant="outline" className="font-normal">{SOURCE_LABEL[s.source]}</Badge>}
                      <DeadlineBadge s={s} />
                    </span>
                  </span>
                  <ChevronRight className="mt-2 h-4 w-4 shrink-0 text-muted-foreground" />
                </button>
              </motion.li>
            ))}
          </ul>
          <div className="flex items-center justify-between gap-3 border-t bg-muted/30 px-4 py-3 text-sm">
            <span className="text-muted-foreground">
              {((page - 1) * PAGE + 1).toLocaleString('en-IN')}–{Math.min(page * PAGE, total).toLocaleString('en-IN')} of {total.toLocaleString('en-IN')}
            </span>
            <div className="flex items-center gap-2">
              <Button size="icon" variant="outline" className="h-8 w-8" disabled={page <= 1} onClick={() => setPage((p) => p - 1)} aria-label="Previous page"><ChevronLeft className="h-4 w-4" /></Button>
              <span className="tabular-nums text-muted-foreground">{page} / {pages}</span>
              <Button size="icon" variant="outline" className="h-8 w-8" disabled={page >= pages} onClick={() => setPage((p) => p + 1)} aria-label="Next page"><ChevronRight className="h-4 w-4" /></Button>
            </div>
          </div>
        </Card>
      )}

      <SchemeSheet scheme={openScheme} onClose={() => setOpenId(null)}
        onEdit={(s) => setForm({ mode: 'edit', scheme: s })}
        onNext={nextUnverified ? () => setOpenId(nextUnverified.id) : null} />

      {form?.mode === 'add' && (
        <SchemeFormDialog open title="Add a scheme" submitLabel="Add scheme" initial={emptyScheme}
          description="It appears in the citizen app right away. Citizens whose profile matches are alerted on the next scheme sync."
          onSubmit={createScheme} onDone={afterSave('Scheme added. Matching citizens will be alerted on the next sync.')} onClose={() => setForm(null)} />
      )}
      {form?.mode === 'edit' && (
        <SchemeFormDialog open key={form.scheme.id} title="Edit scheme" submitLabel="Save changes" initial={toForm(form.scheme)}
          description="Changes show in the app straight away. Editing who can apply also updates how citizens are matched."
          onSubmit={(p) => updateScheme(form.scheme.id, p)} onDone={afterSave('Scheme updated')} onClose={() => setForm(null)} />
      )}
    </div>
  );
}
