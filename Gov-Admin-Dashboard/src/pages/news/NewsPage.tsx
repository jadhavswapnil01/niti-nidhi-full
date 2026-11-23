import { useMemo, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { AnimatePresence, motion } from 'framer-motion';
import { BellRing, Eye, EyeOff, Loader2, Megaphone, Pencil, Plus, Search, Trash2, Users } from 'lucide-react';
import { toast } from 'sonner';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Textarea } from '@/components/ui/textarea';
import { useAuth } from '@/context/AuthContext';
import { createNews, deleteNews, fetchNewsRecords, NewsPayload, NewsRecord, updateNews } from '@/lib/adminApi';
import { cn } from '@/lib/utils';

interface NewsPageProps {
  type: 'gram_panchayat' | 'zilla_parishad';
}

const CATEGORIES: { id: NewsRecord['category']; label: string }[] = [
  { id: 'announcement', label: 'Announcement' },
  { id: 'event', label: 'Event / meeting' },
  { id: 'alert', label: 'Alert' },
  { id: 'scheme', label: 'Scheme' },
  { id: 'development', label: 'Development work' },
];
const catLabel = (id: string) => CATEGORIES.find((c) => c.id === id)?.label ?? id;

const PRIORITY = {
  normal: { label: 'Normal', hint: 'Shows in the app news list', cls: 'border-border' },
  important: { label: 'Important', hint: 'Also sends a phone alert', cls: 'border-warning' },
  urgent: { label: 'Urgent', hint: 'Phone alert, shown first', cls: 'border-destructive' },
} as const;

const fmt = (iso: string) => new Date(iso).toLocaleString('en-IN', { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' });

function audienceLabel(n: NewsRecord) {
  if (n.location_name) return `${n.location_name} only`;
  return { all: 'Whole district', gram_panchayat: 'Villages', urban: 'City areas' }[n.target_audience];
}

// ---------------------------------------------------------------- composer
function Composer({ item, isGP, village, onClose }: { item: NewsRecord | null; isGP: boolean; village: string; onClose: () => void }) {
  const qc = useQueryClient();
  const [f, setF] = useState<NewsPayload>(() => item
    ? { title: item.title, content: item.content, category: item.category, priority: item.priority, target_audience: item.target_audience }
    : { title: '', content: '', category: 'announcement', priority: 'normal', target_audience: 'all' });
  const set = <K extends keyof NewsPayload>(k: K, v: NewsPayload[K]) => setF((x) => ({ ...x, [k]: v }));

  const m = useMutation({
    mutationFn: () => (item ? updateNews(item.id, f) : createNews(f)),
    onSuccess: () => {
      toast.success(item ? 'Notice updated' : f.priority === 'normal' ? 'Notice published in the app' : 'Notice published and phone alerts sent');
      qc.invalidateQueries({ queryKey: ['news'] });
      onClose();
    },
    onError: (e: Error) => toast.error(e.message),
  });
  const alertTitle = `${f.priority === 'urgent' ? 'Urgent alert' : 'Important update'}: ${f.title || 'Your title'}`;

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="sm:max-w-xl">
        <DialogHeader>
          <DialogTitle>{item ? 'Edit notice' : 'New notice'}</DialogTitle>
          <DialogDescription>
            {isGP ? `Goes to citizens of ${village} in the app.` : 'Goes to citizens across the district in the app.'}
          </DialogDescription>
        </DialogHeader>
        <div className="space-y-4 py-1">
          <div>
            <Label>Title</Label>
            <Input className="mt-1.5" maxLength={300} value={f.title} placeholder="Gram Sabha on Friday, 15 November" onChange={(e) => set('title', e.target.value)} />
          </div>
          <div>
            <Label>Message</Label>
            <Textarea className="mt-1.5" rows={5} value={f.content} onChange={(e) => set('content', e.target.value)}
              placeholder="Time, place and what people should bring or do. Keep it short and clear." />
            <p className="mt-1 text-xs text-muted-foreground">{f.content.length} characters · the first 180 show in the phone alert</p>
          </div>
          <div className={cn('grid grid-cols-1 gap-4', !isGP && 'sm:grid-cols-2')}>
            <div>
              <Label>Type</Label>
              <Select value={f.category} onValueChange={(v) => set('category', v as NewsRecord['category'])}>
                <SelectTrigger className="mt-1.5"><SelectValue /></SelectTrigger>
                <SelectContent>{CATEGORIES.map((c) => <SelectItem key={c.id} value={c.id}>{c.label}</SelectItem>)}</SelectContent>
              </Select>
            </div>
            {!isGP && (
              <div>
                <Label>Who should see it</Label>
                <Select value={f.target_audience} onValueChange={(v) => set('target_audience', v as NewsRecord['target_audience'])}>
                  <SelectTrigger className="mt-1.5"><SelectValue /></SelectTrigger>
                  <SelectContent>
                    <SelectItem value="all">Whole district</SelectItem>
                    <SelectItem value="gram_panchayat">Villages only</SelectItem>
                    <SelectItem value="urban">City areas only</SelectItem>
                  </SelectContent>
                </Select>
              </div>
            )}
          </div>
          <div>
            <Label>How important</Label>
            {/* phones: one choice per row, the hint beside its name; three across from sm up */}
            <div className="mt-1.5 grid grid-cols-1 gap-2 sm:grid-cols-3">
              {(Object.keys(PRIORITY) as NewsRecord['priority'][]).map((p) => (
                <button key={p} type="button" onClick={() => set('priority', p)} aria-pressed={f.priority === p}
                  className={cn('flex items-baseline justify-between gap-3 rounded-lg border p-3 text-left transition-colors sm:block sm:p-2.5',
                    f.priority === p ? 'border-primary bg-primary/5' : 'hover:bg-muted')}>
                  <div className="text-sm font-medium">{PRIORITY[p].label}</div>
                  <div className="text-[11px] leading-tight text-muted-foreground">{PRIORITY[p].hint}</div>
                </button>
              ))}
            </div>
          </div>
          {f.priority !== 'normal' && !item && (
            <motion.div initial={{ opacity: 0, y: -4 }} animate={{ opacity: 1, y: 0 }} className="rounded-xl border bg-muted/40 p-3">
              <div className="mb-1.5 text-[11px] font-medium uppercase tracking-wide text-muted-foreground">Phone alert preview</div>
              <div className="rounded-lg bg-card p-3 shadow-sm">
                <div className="flex items-center gap-2 text-xs text-muted-foreground"><BellRing className="h-3.5 w-3.5" /> Niti Nidhi · now</div>
                <div className="mt-1 line-clamp-1 text-sm font-semibold">{alertTitle}</div>
                <div className="line-clamp-2 text-xs text-muted-foreground">{f.content.slice(0, 180) || 'Your message'}</div>
              </div>
            </motion.div>
          )}
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={onClose}>Cancel</Button>
          <Button disabled={!f.title.trim() || !f.content.trim() || m.isPending} onClick={() => m.mutate()}>
            {m.isPending && <Loader2 className="mr-2 h-4 w-4 animate-spin" />} {item ? 'Save' : 'Publish'}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

// ---------------------------------------------------------------- page
export function NewsPage({ type }: NewsPageProps) {
  const { user } = useAuth();
  const isGP = type === 'gram_panchayat';
  const village = user?.panchayat_name || 'your village';
  const qc = useQueryClient();
  const [search, setSearch] = useState('');
  const [category, setCategory] = useState('all');
  const [editing, setEditing] = useState<NewsRecord | 'new' | null>(null);

  const { data = [], isLoading, isError, refetch } = useQuery({ queryKey: ['news', 'records'], queryFn: () => fetchNewsRecords() });

  const toggle = useMutation({
    mutationFn: (n: NewsRecord) => updateNews(n.id, { is_active: !n.is_active }),
    onSuccess: (n) => { toast.success(n.is_active ? 'Visible in the app again' : 'Hidden from the app'); qc.invalidateQueries({ queryKey: ['news'] }); },
    onError: (e: Error) => toast.error(e.message),
  });
  const remove = useMutation({
    mutationFn: (id: string) => deleteNews(id),
    onSuccess: () => { toast.success('Notice deleted'); qc.invalidateQueries({ queryKey: ['news'] }); },
    onError: (e: Error) => toast.error(e.message),
  });

  const shown = useMemo(() => {
    const q = search.trim().toLowerCase();
    return data.filter((n) => (category === 'all' || n.category === category)
      && (!q || n.title.toLowerCase().includes(q) || n.content.toLowerCase().includes(q)));
  }, [data, search, category]);

  const stats = {
    live: data.filter((n) => n.is_active).length,
    alerts: data.filter((n) => n.priority !== 'normal').length,
    reads: data.reduce((t, n) => t + n.views_count, 0),
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h2 className="text-2xl font-bold">News & notices</h2>
          <p className="text-muted-foreground">
            {isGP ? `Notices for citizens of ${village}. Important ones also reach their phones.` : 'Notices for citizens across the district. Important ones also reach their phones.'}
          </p>
        </div>
        <Button className="bg-accent text-accent-foreground hover:bg-accent/90" onClick={() => setEditing('new')}>
          <Plus className="mr-2 h-4 w-4" /> New notice
        </Button>
      </div>

      <div className="grid grid-cols-3 gap-3">
        {[
          { label: 'Live in the app', value: stats.live, icon: Megaphone, tone: 'bg-primary/10 text-primary' },
          { label: 'Sent as phone alerts', value: stats.alerts, icon: BellRing, tone: 'bg-warning/10 text-warning' },
          { label: 'Times read by citizens', value: stats.reads, icon: Users, tone: 'bg-success/10 text-success' },
        ].map((s, i) => (
          <motion.div key={s.label} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0, transition: { delay: i * 0.05 } }}
            className="flex items-center gap-3 rounded-xl border bg-card p-3 shadow-sm sm:p-4">
            <div className={cn('hidden h-10 w-10 items-center justify-center rounded-lg sm:flex', s.tone)}><s.icon className="h-5 w-5" /></div>
            <div>
              <div className="text-xl font-semibold leading-none">{isLoading ? '–' : s.value}</div>
              <div className="mt-1 text-xs text-muted-foreground">{s.label}</div>
            </div>
          </motion.div>
        ))}
      </div>

      <Card>
        <CardContent className="flex flex-col gap-3 p-4 sm:flex-row">
          <div className="relative flex-1">
            <Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
            <Input className="pl-9" placeholder="Search notices" value={search} onChange={(e) => setSearch(e.target.value)} />
          </div>
          <Select value={category} onValueChange={setCategory}>
            <SelectTrigger className="sm:w-[200px]"><SelectValue /></SelectTrigger>
            <SelectContent>
              <SelectItem value="all">All types</SelectItem>
              {CATEGORIES.map((c) => <SelectItem key={c.id} value={c.id}>{c.label}</SelectItem>)}
            </SelectContent>
          </Select>
        </CardContent>
      </Card>

      {isLoading ? (
        <div className="space-y-3">{[0, 1, 2].map((i) => <div key={i} className="h-28 animate-pulse rounded-xl bg-muted" />)}</div>
      ) : isError ? (
        <Card><CardContent className="py-12 text-center">
          <p className="text-sm text-destructive">Could not load notices.</p>
          <Button variant="outline" size="sm" className="mt-3" onClick={() => refetch()}>Try again</Button>
        </CardContent></Card>
      ) : shown.length === 0 ? (
        <Card><CardContent className="py-14 text-center text-muted-foreground">
          <Megaphone className="mx-auto mb-3 h-10 w-10 opacity-30" />
          {data.length ? 'No notices match.' : 'No notices yet. Publish one to reach citizens in the app.'}
        </CardContent></Card>
      ) : (
        <div className="space-y-3">
          <AnimatePresence initial={false}>
            {shown.map((n, i) => {
              const own = !isGP || n.location_name === user?.panchayat_name;
              return (
                <motion.div key={n.id} layout initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0, transition: { delay: Math.min(i * 0.03, 0.3) } }}
                  exit={{ opacity: 0, x: 30 }}>
                  <Card className={cn('border-l-4 transition-shadow hover:shadow-md', PRIORITY[n.priority].cls, !n.is_active && 'opacity-60')}>
                    <CardContent className="flex flex-col gap-3 p-4 sm:flex-row sm:items-start">
                      <div className="min-w-0 flex-1 space-y-1.5">
                        <div className="flex flex-wrap items-center gap-1.5">
                          {n.priority !== 'normal' && (
                            <Badge className={n.priority === 'urgent' ? 'bg-destructive text-destructive-foreground' : 'bg-warning text-warning-foreground'}>
                              {PRIORITY[n.priority].label}
                            </Badge>
                          )}
                          <Badge variant="outline" className="font-normal">{catLabel(n.category)}</Badge>
                          <Badge variant="secondary" className="font-normal">{audienceLabel(n)}</Badge>
                          {!n.is_active && <Badge variant="outline" className="font-normal">Hidden</Badge>}
                        </div>
                        <h3 className="font-semibold leading-snug">{n.title}</h3>
                        <p className="line-clamp-2 whitespace-pre-line text-sm text-muted-foreground">{n.content}</p>
                        <p className="text-xs text-muted-foreground">
                          {n.publishing_authority} · {fmt(n.published_at)} · read {n.views_count} time{n.views_count === 1 ? '' : 's'}
                        </p>
                      </div>
                      {own && (
                        <div className="-ml-2 flex shrink-0 gap-1 sm:ml-0">
                          <Button size="icon" variant="ghost" aria-label="Edit" onClick={() => setEditing(n)}><Pencil className="h-4 w-4" /></Button>
                          <Button size="icon" variant="ghost" aria-label={n.is_active ? 'Hide from app' : 'Show in app'} title={n.is_active ? 'Hide from app' : 'Show in app'}
                            disabled={toggle.isPending} onClick={() => toggle.mutate(n)}>
                            {n.is_active ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                          </Button>
                          <Button size="icon" variant="ghost" aria-label="Delete" className="text-destructive hover:bg-destructive/10 hover:text-destructive"
                            onClick={() => window.confirm(`Delete "${n.title}"? Citizens will no longer see it.`) && remove.mutate(n.id)}>
                            <Trash2 className="h-4 w-4" />
                          </Button>
                        </div>
                      )}
                    </CardContent>
                  </Card>
                </motion.div>
              );
            })}
          </AnimatePresence>
        </div>
      )}

      {editing && <Composer item={editing === 'new' ? null : editing} isGP={isGP} village={village} onClose={() => setEditing(null)} />}
    </div>
  );
}
