import { useMemo, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { AnimatePresence, motion } from 'framer-motion';
import {
  Briefcase, CalendarClock, ChevronRight, FileText, Inbox, Loader2, Mail, MapPin, Pencil, Phone, Plus, Search, UserCheck, Users,
} from 'lucide-react';
import { toast } from 'sonner';
import { FilePreview } from '@/components/FilePreview';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from '@/components/ui/sheet';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { Textarea } from '@/components/ui/textarea';
import { useAuth } from '@/context/AuthContext';
import {
  createVacancy, fetchApplications, fetchLocationOptions, fetchVacancies, JobApplicationRecord, updateApplication, updateVacancy,
  Vacancy, VacancyPayload,
} from '@/lib/adminApi';
import { cn } from '@/lib/utils';

interface VacanciesPageProps {
  type: 'gram_panchayat' | 'zilla_parishad';
}

const APP_STATUS: Record<JobApplicationRecord['status'], { label: string; cls: string }> = {
  submitted: { label: 'New', cls: 'bg-primary/10 text-primary' },
  under_review: { label: 'Reviewing', cls: 'bg-muted text-foreground' },
  shortlisted: { label: 'Shortlisted', cls: 'bg-accent/15 text-accent' },
  selected: { label: 'Selected', cls: 'bg-success/10 text-success' },
  rejected: { label: 'Not selected', cls: 'bg-destructive/10 text-destructive' },
};
// what the applicant is told when an officer moves them to each step
const TELLS: Partial<Record<JobApplicationRecord['status'], string>> = {
  under_review: 'Applicant is told the office is reviewing it.',
  shortlisted: 'Applicant gets a "you are shortlisted" alert.',
  selected: 'Applicant gets a "you are selected" alert; counts towards positions filled.',
  rejected: 'Applicant is told politely that they were not selected.',
};

const fmtDate = (iso: string) => new Date(iso).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' });
const daysLeft = (iso: string) => Math.ceil((new Date(iso).getTime() - Date.now()) / 86400_000);

function VacancyState({ v }: { v: Vacancy }) {
  if (v.status === 'filled') return <Badge className="bg-success/10 text-success hover:bg-success/10">Filled</Badge>;
  if (v.status === 'closed') return <Badge variant="outline">Closed</Badge>;
  const d = daysLeft(v.deadline);
  if (d < 0) return <Badge variant="outline">Last date passed</Badge>;
  return <Badge variant="outline" className={cn('gap-1 font-normal', d <= 3 && 'border-warning/40 text-warning')}><CalendarClock className="h-3 w-3" /> {d === 0 ? 'Closes today' : `${d} days left`}</Badge>;
}

// ---------------------------------------------------------------- post / edit vacancy
function VacancyDialog({ vacancy, defaultLocation, onClose }: { vacancy: Vacancy | null; defaultLocation?: string | null; onClose: () => void }) {
  const qc = useQueryClient();
  const locations = useQuery({ queryKey: ['location-options'], queryFn: fetchLocationOptions, staleTime: 10 * 60_000 });
  const in30 = new Date(Date.now() + 30 * 86400_000).toISOString().slice(0, 10);
  const [f, setF] = useState<VacancyPayload>(() => vacancy
    ? { title: vacancy.title, department: vacancy.department, location: vacancy.location, location_text: vacancy.location_text,
        salary_range: vacancy.salary_range, eligibility: vacancy.eligibility, description: vacancy.description,
        deadline: vacancy.deadline.slice(0, 10), total_positions: vacancy.total_positions }
    : { title: '', department: '', location: defaultLocation || '', location_text: '', salary_range: '', eligibility: '',
        description: '', deadline: in30, total_positions: 1 });
  const set = <K extends keyof VacancyPayload>(k: K, v: VacancyPayload[K]) => setF((x) => ({ ...x, [k]: v }));

  const m = useMutation({
    mutationFn: () => {
      const place = locations.data?.find((l) => l.id === f.location);
      const body = { ...f, location_text: f.location_text.trim() || place?.name || '', deadline: `${f.deadline.slice(0, 10)}T23:59:00` };
      return vacancy ? updateVacancy(vacancy.id, body) : createVacancy(body);
    },
    onSuccess: () => {
      toast.success(vacancy ? 'Vacancy updated' : 'Vacancy posted. Job seekers in the taluka get an alert in the app.');
      qc.invalidateQueries({ queryKey: ['vacancies'] });
      onClose();
    },
    onError: (e: Error) => toast.error(e.message),
  });
  const ok = f.title.trim() && f.department.trim() && f.location && f.eligibility.trim() && f.description.trim() && f.deadline && f.total_positions > 0;

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="sm:max-w-xl">
        <DialogHeader>
          <DialogTitle>{vacancy ? 'Edit vacancy' : 'Post a vacancy'}</DialogTitle>
          <DialogDescription>Citizens apply from the app. You review applicants here and they are told the result.</DialogDescription>
        </DialogHeader>
        <div className="grid grid-cols-1 gap-4 py-1 sm:grid-cols-2">
          <div className="sm:col-span-2"><Label>Post</Label><Input className="mt-1.5" value={f.title} placeholder="Anganwadi helper" onChange={(e) => set('title', e.target.value)} /></div>
          <div><Label>Department</Label><Input className="mt-1.5" value={f.department} placeholder="Women & Child Development" onChange={(e) => set('department', e.target.value)} /></div>
          <div>
            <Label>Place</Label>
            <Select value={f.location} onValueChange={(v) => set('location', v)}>
              <SelectTrigger className="mt-1.5"><SelectValue placeholder="Choose" /></SelectTrigger>
              <SelectContent>
                {(locations.data || []).slice().sort((a, b) => a.name.localeCompare(b.name)).map((l) => (
                  <SelectItem key={l.id} value={l.id}>{l.name}{l.taluka ? ` · ${l.taluka}` : ''}</SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
          <div><Label>Pay</Label><Input className="mt-1.5" value={f.salary_range} placeholder="Rs 8,000 a month" onChange={(e) => set('salary_range', e.target.value)} /></div>
          <div className="grid grid-cols-2 gap-3">
            <div><Label>Posts</Label><Input className="mt-1.5" type="number" min={1} value={f.total_positions} onChange={(e) => set('total_positions', Math.max(1, Number(e.target.value) || 1))} /></div>
            <div><Label>Last date</Label><Input className="mt-1.5" type="date" value={f.deadline.slice(0, 10)} onChange={(e) => set('deadline', e.target.value)} /></div>
          </div>
          <div className="sm:col-span-2"><Label>Who can apply</Label><Textarea className="mt-1.5" rows={2} value={f.eligibility} placeholder="Women aged 18 to 35, 10th pass, resident of the village" onChange={(e) => set('eligibility', e.target.value)} /></div>
          <div className="sm:col-span-2"><Label>About the work</Label><Textarea className="mt-1.5" rows={4} value={f.description} onChange={(e) => set('description', e.target.value)} /></div>
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={onClose}>Cancel</Button>
          <Button disabled={!ok || m.isPending} onClick={() => m.mutate()}>
            {m.isPending && <Loader2 className="mr-2 h-4 w-4 animate-spin" />} {vacancy ? 'Save' : 'Post vacancy'}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

// ---------------------------------------------------------------- one applicant
function ApplicantCard({ a, showPost }: { a: JobApplicationRecord; showPost?: boolean }) {
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const [viewing, setViewing] = useState(false);
  const [notes, setNotes] = useState(a.notes || '');
  const m = useMutation({
    mutationFn: (patch: { status?: JobApplicationRecord['status']; notes?: string }) => updateApplication(a.id, patch),
    onSuccess: (r, patch) => {
      toast.success(patch.status ? `${r.applicant_name}: ${APP_STATUS[r.status].label}. They have been notified.` : 'Notes saved');
      qc.invalidateQueries({ queryKey: ['applications'] });
      qc.invalidateQueries({ queryKey: ['vacancies'] });
    },
    onError: (e: Error) => toast.error(e.message),
  });
  return (
    <div className="rounded-lg border p-3">
      {a.resume && (
        <FilePreview open={viewing} onClose={() => setViewing(false)} title={`Resume · ${a.applicant_name}`}
          files={[{ url: a.resume, type: a.resume_type, name: `${a.applicant_name} resume` }]} />
      )}
      <div className="flex items-start gap-3">
        <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-primary/10 text-sm font-semibold text-primary">
          {a.applicant_name.split(/\s+/).map((p) => p[0]).join('').slice(0, 2).toUpperCase()}
        </div>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-medium">{a.applicant_name}</span>
            <span className={cn('rounded-full px-2 py-0.5 text-[11px] font-medium', APP_STATUS[a.status].cls)}>{APP_STATUS[a.status].label}</span>
          </div>
          {showPost && <div className="truncate text-xs text-muted-foreground">{a.vacancy_title}</div>}
          <div className="mt-1 flex flex-wrap gap-x-3 gap-y-1 text-xs">
            {a.applicant_phone && <a href={`tel:${a.applicant_phone}`} className="inline-flex items-center gap-1 text-primary hover:underline"><Phone className="h-3 w-3" />{a.applicant_phone}</a>}
            {a.applicant_email && <a href={`mailto:${a.applicant_email}`} className="inline-flex items-center gap-1 text-primary hover:underline"><Mail className="h-3 w-3" />{a.applicant_email}</a>}
            {a.resume && (
              <button type="button" onClick={() => setViewing(true)} className="inline-flex items-center gap-1 text-primary hover:underline">
                <FileText className="h-3 w-3" />Resume
              </button>
            )}
            <span className="text-muted-foreground">Applied {fmtDate(a.applied_at)}</span>
          </div>
        </div>
        <Button size="icon" variant="ghost" className="h-8 w-8 shrink-0" aria-label="Details" onClick={() => setOpen((o) => !o)}>
          <ChevronRight className={cn('h-4 w-4 transition-transform', open && 'rotate-90')} />
        </Button>
      </div>
      <AnimatePresence initial={false}>
        {open && (
          <motion.div initial={{ height: 0, opacity: 0 }} animate={{ height: 'auto', opacity: 1 }} exit={{ height: 0, opacity: 0 }} className="overflow-hidden">
            <div className="mt-3 space-y-3 border-t pt-3">
              {a.cover_letter && <p className="whitespace-pre-line rounded-md bg-muted/50 p-2.5 text-sm">{a.cover_letter}</p>}
              <div>
                <Label className="text-xs">Decision</Label>
                <div className="mt-1.5 flex flex-wrap gap-1.5">
                  {(['under_review', 'shortlisted', 'selected', 'rejected'] as const).map((st) => (
                    <Button key={st} size="sm" variant={a.status === st ? 'default' : 'outline'} className="h-8" disabled={m.isPending || a.status === st}
                      onClick={() => m.mutate({ status: st })}>
                      {APP_STATUS[st].label}
                    </Button>
                  ))}
                </div>
                {a.status !== 'submitted' && TELLS[a.status] && <p className="mt-1 text-[11px] text-muted-foreground">{TELLS[a.status]}{a.reviewed_by_name ? ` Last changed by ${a.reviewed_by_name}.` : ''}</p>}
              </div>
              <div>
                <Label className="text-xs">Office notes (not shown to the applicant)</Label>
                <div className="mt-1.5 flex gap-2">
                  <Input value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="Interview on 20 Nov" />
                  <Button size="sm" variant="outline" disabled={notes === (a.notes || '') || m.isPending} onClick={() => m.mutate({ notes })}>Save</Button>
                </div>
              </div>
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}

function ApplicantsSheet({ vacancy, onClose }: { vacancy: Vacancy | null; onClose: () => void }) {
  const [filter, setFilter] = useState<string>('all');
  const apps = useQuery({ queryKey: ['applications', vacancy?.id], queryFn: () => fetchApplications({ vacancy: vacancy!.id }), enabled: !!vacancy });
  const list = (apps.data || []).filter((a) => filter === 'all' || a.status === filter);
  return (
    <Sheet open={!!vacancy} onOpenChange={(o) => !o && onClose()}>
      <SheetContent className="w-full overflow-y-auto sm:max-w-xl">
        {vacancy && (
          <div className="space-y-5">
            <SheetHeader className="text-left">
              <SheetTitle>{vacancy.title}</SheetTitle>
              <SheetDescription>{vacancy.department} · {vacancy.location_text} · {vacancy.filled_positions}/{vacancy.total_positions} filled</SheetDescription>
            </SheetHeader>
            <div className="flex flex-wrap gap-1.5">
              {['all', 'submitted', 'shortlisted', 'selected', 'rejected'].map((st) => (
                <Button key={st} size="sm" variant={filter === st ? 'default' : 'outline'} className="h-8 text-xs" onClick={() => setFilter(st)}>
                  {st === 'all' ? `All (${apps.data?.length ?? 0})` : APP_STATUS[st as JobApplicationRecord['status']].label}
                </Button>
              ))}
            </div>
            {apps.isLoading ? <div className="space-y-2">{[0, 1].map((i) => <div key={i} className="h-20 animate-pulse rounded-lg bg-muted" />)}</div>
              : list.length ? <div className="space-y-2">{list.map((a) => <ApplicantCard key={a.id} a={a} />)}</div>
                : <p className="py-10 text-center text-sm text-muted-foreground">No applications here yet.</p>}
          </div>
        )}
      </SheetContent>
    </Sheet>
  );
}

// ---------------------------------------------------------------- page
export default function VacanciesPage({ type }: VacanciesPageProps) {
  const { user } = useAuth();
  const qc = useQueryClient();
  const [search, setSearch] = useState('');
  const [editing, setEditing] = useState<Vacancy | 'new' | null>(null);
  const [viewing, setViewing] = useState<Vacancy | null>(null);
  const [appFilter, setAppFilter] = useState('submitted');

  const vacancies = useQuery({ queryKey: ['vacancies'], queryFn: fetchVacancies });
  const allApps = useQuery({ queryKey: ['applications', 'all'], queryFn: () => fetchApplications() });

  const close = useMutation({
    mutationFn: (v: Vacancy) => updateVacancy(v.id, { status: v.status === 'open' ? 'closed' : 'open' }),
    onSuccess: (v) => { toast.success(v.status === 'open' ? 'Vacancy reopened' : 'Vacancy closed; citizens can no longer apply'); qc.invalidateQueries({ queryKey: ['vacancies'] }); },
    onError: (e: Error) => toast.error(e.message),
  });

  const list = useMemo(() => {
    const q = search.trim().toLowerCase();
    return (vacancies.data || []).filter((v) => !q || [v.title, v.department, v.location_text].some((x) => x.toLowerCase().includes(q)));
  }, [vacancies.data, search]);
  const apps = allApps.data || [];
  const stats = {
    open: (vacancies.data || []).filter((v) => v.status === 'open' && daysLeft(v.deadline) >= 0).length,
    received: apps.length,
    waiting: apps.filter((a) => a.status === 'submitted').length,
    filled: (vacancies.data || []).reduce((t, v) => t + v.filled_positions, 0),
  };
  const viewingLive = viewing ? (vacancies.data || []).find((v) => v.id === viewing.id) || viewing : null;

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h2 className="text-2xl font-bold">Jobs & vacancies</h2>
          <p className="text-muted-foreground">Post local jobs, review applicants and let them know the outcome in the app.</p>
        </div>
        <Button className="bg-accent text-accent-foreground hover:bg-accent/90" onClick={() => setEditing('new')}>
          <Plus className="mr-2 h-4 w-4" /> Post vacancy
        </Button>
      </div>

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        {[
          { label: 'Open vacancies', value: stats.open, icon: Briefcase, tone: 'bg-primary/10 text-primary' },
          { label: 'Applications received', value: stats.received, icon: Users, tone: 'bg-accent/10 text-accent' },
          { label: 'Waiting for review', value: stats.waiting, icon: Inbox, tone: 'bg-warning/10 text-warning' },
          { label: 'Posts filled', value: stats.filled, icon: UserCheck, tone: 'bg-success/10 text-success' },
        ].map((s, i) => (
          <motion.div key={s.label} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0, transition: { delay: i * 0.05 } }}
            className="flex items-center gap-2.5 rounded-xl border bg-card p-3 shadow-sm sm:gap-3 sm:p-4">
            <div className={cn('flex h-9 w-9 shrink-0 items-center justify-center rounded-lg sm:h-10 sm:w-10', s.tone)}><s.icon className="h-4 w-4 sm:h-5 sm:w-5" /></div>
            <div className="min-w-0">
              <div className="text-xl font-semibold leading-none">{vacancies.isLoading ? '–' : s.value}</div>
              <div className="mt-1 text-xs text-muted-foreground">{s.label}</div>
            </div>
          </motion.div>
        ))}
      </div>

      <Tabs defaultValue="vacancies">
        <TabsList>
          <TabsTrigger value="vacancies">Vacancies</TabsTrigger>
          <TabsTrigger value="applications">Applications{stats.waiting ? ` (${stats.waiting} new)` : ''}</TabsTrigger>
        </TabsList>

        <TabsContent value="vacancies" className="mt-4 space-y-4">
          <div className="relative">
            <Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
            <Input className="pl-9" placeholder="Search post, department or place" value={search} onChange={(e) => setSearch(e.target.value)} />
          </div>
          {vacancies.isLoading ? (
            <div className="grid grid-cols-1 gap-3 md:grid-cols-2">{[0, 1].map((i) => <div key={i} className="h-44 animate-pulse rounded-xl bg-muted" />)}</div>
          ) : list.length === 0 ? (
            <Card><CardContent className="py-14 text-center text-muted-foreground">
              <Briefcase className="mx-auto mb-3 h-10 w-10 opacity-30" />
              {vacancies.data?.length ? 'No vacancies match.' : 'No vacancies yet. Post one and job seekers nearby get an alert.'}
            </CardContent></Card>
          ) : (
            <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
              {list.map((v, i) => (
                <motion.div key={v.id} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0, transition: { delay: Math.min(i * 0.04, 0.3) } }}>
                  <Card className="flex h-full flex-col transition-shadow hover:shadow-md">
                    <CardContent className="flex flex-1 flex-col gap-3 p-5">
                      <div className="flex items-start justify-between gap-3">
                        <div className="min-w-0">
                          <h3 className="font-semibold leading-snug">{v.title}</h3>
                          <p className="text-sm text-muted-foreground">{v.department}</p>
                        </div>
                        <VacancyState v={v} />
                      </div>
                      <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
                        <span className="inline-flex items-center gap-1"><MapPin className="h-3.5 w-3.5" />{v.location_text || v.location_name}</span>
                        {v.salary_range && <span>{v.salary_range}</span>}
                        <span>Last date {fmtDate(v.deadline)}</span>
                      </div>
                      <div>
                        <div className="mb-1 flex justify-between text-xs"><span>{v.filled_positions} of {v.total_positions} posts filled</span><span className="text-muted-foreground">{v.applied_count} applied</span></div>
                        <div className="h-1.5 overflow-hidden rounded-full bg-muted">
                          <motion.div className="h-full bg-success" initial={{ width: 0 }} animate={{ width: `${Math.min(100, (v.filled_positions / v.total_positions) * 100)}%` }} transition={{ duration: 0.6 }} />
                        </div>
                      </div>
                      <div className="mt-auto flex flex-wrap gap-2 border-t pt-3">
                        <Button size="sm" className="flex-1" onClick={() => setViewing(v)}><Users className="mr-1.5 h-3.5 w-3.5" /> Applicants ({v.applied_count})</Button>
                        <Button size="sm" variant="outline" onClick={() => setEditing(v)} aria-label="Edit"><Pencil className="h-3.5 w-3.5" /></Button>
                        {v.status !== 'filled' && (
                          <Button size="sm" variant="ghost" className={cn(v.status === 'open' && 'text-destructive hover:bg-destructive/10 hover:text-destructive')}
                            disabled={close.isPending} onClick={() => close.mutate(v)}>
                            {v.status === 'open' ? 'Close' : 'Reopen'}
                          </Button>
                        )}
                      </div>
                    </CardContent>
                  </Card>
                </motion.div>
              ))}
            </div>
          )}
        </TabsContent>

        <TabsContent value="applications" className="mt-4 space-y-4">
          <div className="flex flex-wrap gap-1.5">
            {['submitted', 'shortlisted', 'selected', 'rejected', 'all'].map((st) => (
              <Button key={st} size="sm" variant={appFilter === st ? 'default' : 'outline'} onClick={() => setAppFilter(st)}>
                {st === 'all' ? 'All' : APP_STATUS[st as JobApplicationRecord['status']].label}
              </Button>
            ))}
          </div>
          {allApps.isLoading ? <div className="h-32 animate-pulse rounded-xl bg-muted" /> : (() => {
            const rows = apps.filter((a) => appFilter === 'all' || a.status === appFilter);
            return rows.length
              ? <div className="grid grid-cols-1 gap-2 lg:grid-cols-2">{rows.map((a) => <ApplicantCard key={a.id} a={a} showPost />)}</div>
              : <Card><CardContent className="py-12 text-center text-sm text-muted-foreground">Nothing here.</CardContent></Card>;
          })()}
        </TabsContent>
      </Tabs>

      {editing && <VacancyDialog vacancy={editing === 'new' ? null : editing} defaultLocation={type === 'gram_panchayat' ? user?.panchayat : null} onClose={() => setEditing(null)} />}
      <ApplicantsSheet vacancy={viewingLive} onClose={() => setViewing(null)} />
    </div>
  );
}
