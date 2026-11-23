// Building blocks shared by the Gram Panchayat and Zilla Parishad home pages.
import { ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { motion } from 'framer-motion';
import { useQuery } from '@tanstack/react-query';
import { AlertTriangle, ArrowRight, ChevronRight, Megaphone, Timer, type LucideIcon } from 'lucide-react';
import { ComplaintRecord, fetchNewsRecords } from '@/lib/adminApi';
import { HOUR, PlaceSummary, formatHours, formatPct, isOpen } from '@/lib/insights';
import { useAuth } from '@/context/AuthContext';
import { cn } from '@/lib/utils';

const greetingFor = (h: number) => (h < 12 ? 'Good morning' : h < 17 ? 'Good afternoon' : 'Good evening');

export function Greeting({ place, children }: { place: string; children?: ReactNode }) {
  const { user } = useAuth();
  const name = user?.first_name || user?.username || '';
  const now = new Date();
  return (
    <motion.div initial={{ opacity: 0, y: -6 }} animate={{ opacity: 1, y: 0 }}
      className="relative overflow-hidden rounded-2xl bg-primary px-5 py-4 text-primary-foreground shadow-sm sm:px-6 sm:py-5">
      <div className="absolute inset-y-0 left-0 w-1 bg-accent" aria-hidden />
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-sm text-primary-foreground/70">{now.toLocaleDateString('en-IN', { weekday: 'long', day: 'numeric', month: 'long' })}</p>
          <h2 className="mt-0.5 text-xl font-semibold sm:text-2xl">{greetingFor(now.getHours())}{name ? `, ${name}` : ''}</h2>
          <p className="text-sm text-primary-foreground/80">{place}</p>
        </div>
        {children}
      </div>
    </motion.div>
  );
}

const TONES = {
  danger: 'text-destructive bg-destructive/10',
  warn: 'text-warning bg-warning/10',
  info: 'text-primary bg-primary/10',
  accent: 'text-accent bg-accent/10',
  ok: 'text-success bg-success/10',
};

// A count that needs action, linking straight to the filtered list.
export function AttentionTile({ to, icon: Icon, label, value, hint, tone, delay = 0 }: {
  to: string; icon: LucideIcon; label: string; value: number | string; hint?: string; tone: keyof typeof TONES; delay?: number;
}) {
  const quiet = value === 0;
  return (
    <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0, transition: { delay } }}>
      <Link to={to} className={cn('group flex h-full items-start gap-2.5 rounded-xl border bg-card p-3 shadow-sm transition-all hover:-translate-y-0.5 hover:shadow-md sm:items-center sm:gap-3 sm:p-4',
        !quiet && tone === 'danger' && 'border-destructive/30')}>
        <div className={cn('flex h-8 w-8 shrink-0 items-center justify-center rounded-lg sm:h-10 sm:w-10', quiet ? 'bg-muted text-muted-foreground' : TONES[tone])}>
          <Icon className="h-4 w-4 sm:h-5 sm:w-5" />
        </div>
        <div className="min-w-0 flex-1">
          <div className={cn('text-xl font-semibold leading-none tabular-nums sm:text-2xl', quiet && 'text-muted-foreground')}>{value}</div>
          <div className="mt-1 line-clamp-2 text-xs text-muted-foreground">{label}</div>
          {hint && <div className="line-clamp-1 text-[11px] text-muted-foreground/80" title={hint}>{hint}</div>}
        </div>
        <ChevronRight className="hidden h-4 w-4 shrink-0 self-center text-muted-foreground opacity-0 transition-opacity group-hover:opacity-100 sm:block" />
      </Link>
    </motion.div>
  );
}

export function Kpi({ label, value, hint, delay = 0 }: { label: string; value: ReactNode; hint?: string; delay?: number }) {
  return (
    <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0, transition: { delay } }} className="rounded-xl border bg-card px-4 py-3 shadow-sm">
      <div className="text-xs text-muted-foreground">{label}</div>
      <div className="mt-1 text-xl font-semibold tabular-nums">{value}</div>
      {hint && <div className="text-[11px] text-muted-foreground">{hint}</div>}
    </motion.div>
  );
}

export function SectionCard({ title, subtitle, action, children, className }: {
  title: string; subtitle?: string; action?: ReactNode; children: ReactNode; className?: string;
}) {
  return (
    <section className={cn('dashboard-section', className)}>
      <div className="mb-4 flex items-start justify-between gap-3">
        <div>
          <h3 className="font-semibold">{title}</h3>
          {subtitle && <p className="text-xs text-muted-foreground">{subtitle}</p>}
        </div>
        {action}
      </div>
      {children}
    </section>
  );
}

export const SeeAll = ({ to, label = 'See all' }: { to: string; label?: string }) => (
  <Link to={to} className="inline-flex shrink-0 items-center gap-1 text-sm font-medium text-primary hover:underline">
    {label} <ArrowRight className="h-3.5 w-3.5" />
  </Link>
);

const span = (ms: number) => formatHours(Math.abs(ms) / HOUR);

// Open complaints ordered by deadline, so the next one to act on is on top.
export function DeadlineList({ records, base, limit = 6 }: { records: ComplaintRecord[]; base: string; limit?: number }) {
  const now = Date.now();
  const rows = records.filter(isOpen)
    .sort((a, b) => (a.due_at ? new Date(a.due_at).getTime() : Infinity) - (b.due_at ? new Date(b.due_at).getTime() : Infinity))
    .slice(0, limit);
  if (!rows.length) return <p className="py-8 text-center text-sm text-muted-foreground">No open complaints. All caught up.</p>;
  return (
    <ul className="-mx-2 divide-y">
      {rows.map((c, i) => {
        const left = c.due_at ? new Date(c.due_at).getTime() - now : null;
        return (
          <motion.li key={c.id} initial={{ opacity: 0, x: -6 }} animate={{ opacity: 1, x: 0, transition: { delay: i * 0.04 } }}>
            <Link to={`${base}/complaints?open=${c.id}`} className="flex items-center gap-3 rounded-lg px-2 py-2.5 transition-colors hover:bg-muted/50">
              <span className={cn('flex h-8 w-8 shrink-0 items-center justify-center rounded-lg',
                left != null && left < 0 ? 'bg-destructive/10 text-destructive' : left != null && left < 24 * HOUR ? 'bg-warning/10 text-warning' : 'bg-muted text-muted-foreground')}>
                {left != null && left < 0 ? <AlertTriangle className="h-4 w-4" /> : <Timer className="h-4 w-4" />}
              </span>
              <span className="min-w-0 flex-1">
                <span className="block truncate text-sm font-medium">{c.title}</span>
                <span className="block truncate text-xs text-muted-foreground">{c.ticket_number} · {c.location_name} · {c.priority}</span>
              </span>
              <span className={cn('shrink-0 text-xs font-medium tabular-nums',
                left == null ? 'text-muted-foreground' : left < 0 ? 'text-destructive' : left < 24 * HOUR ? 'text-warning' : 'text-muted-foreground')}>
                {left == null ? 'No deadline' : left < 0 ? `${span(left)} late` : `${span(left)} left`}
              </span>
            </Link>
          </motion.li>
        );
      })}
    </ul>
  );
}

// Per-place performance, most in need of attention first.
export function PlacesTable({ places, limit, taluka }: { places: PlaceSummary[]; limit?: number; taluka?: Record<string, string | null> }) {
  const rows = limit ? places.slice(0, limit) : places;
  if (!rows.length) return <p className="py-8 text-center text-sm text-muted-foreground">No complaints filed yet.</p>;
  return (
    <>
    {/* phones: one card per place instead of a six-column table */}
    <ul className="divide-y sm:hidden">
      {rows.map((p) => (
        <li key={p.id} className="py-3 first:pt-0 last:pb-0">
          <div className="flex items-baseline justify-between gap-3">
            <div className="min-w-0">
              <div className="truncate font-medium">{p.name}</div>
              {taluka?.[p.id] && <div className="text-xs text-muted-foreground">{taluka[p.id]}</div>}
            </div>
            <span className={cn('shrink-0 text-sm tabular-nums', p.overdue > 0 ? 'font-semibold text-destructive' : 'text-muted-foreground')}>
              {p.overdue > 0 ? `${p.overdue} past deadline` : 'On track'}
            </span>
          </div>
          <dl className="mt-2 grid grid-cols-4 gap-2 text-center">
            {[
              ['Open', String(p.open), ''],
              ['On time', formatPct(p.onTimeRate), p.onTimeRate != null && p.onTimeRate < 0.6 ? 'text-warning' : ''],
              ['Fix time', formatHours(p.medianHours), ''],
              ['Rating', p.rating ? `${p.rating.toFixed(1)} ★` : '—', ''],
            ].map(([label, value, tone]) => (
              <div key={label} className="rounded-lg bg-muted/50 px-1 py-1.5">
                <dt className="text-[11px] text-muted-foreground">{label}</dt>
                <dd className={cn('text-sm font-medium tabular-nums', tone)}>{value}</dd>
              </div>
            ))}
          </dl>
        </li>
      ))}
    </ul>
    <div className="-mx-2 hidden overflow-x-auto sm:block">
      <table className="w-full min-w-[560px] text-sm">
        <thead>
          <tr className="text-left text-xs text-muted-foreground">
            <th className="px-2 pb-2 font-medium">Place</th>
            <th className="px-2 pb-2 text-right font-medium">Open</th>
            <th className="px-2 pb-2 text-right font-medium">Past deadline</th>
            <th className="px-2 pb-2 text-right font-medium">On time (30 d)</th>
            <th className="px-2 pb-2 text-right font-medium">Typical fix time</th>
            <th className="px-2 pb-2 text-right font-medium">Rating</th>
          </tr>
        </thead>
        <tbody className="divide-y">
          {rows.map((p, i) => (
            <motion.tr key={p.id} initial={{ opacity: 0 }} animate={{ opacity: 1, transition: { delay: Math.min(i * 0.03, 0.3) } }}>
              <td className="px-2 py-2.5">
                <div className="font-medium">{p.name}</div>
                {taluka?.[p.id] && <div className="text-xs text-muted-foreground">{taluka[p.id]}</div>}
              </td>
              <td className="px-2 py-2.5 text-right tabular-nums">{p.open}</td>
              <td className={cn('px-2 py-2.5 text-right tabular-nums', p.overdue > 0 && 'font-semibold text-destructive')}>{p.overdue}</td>
              <td className={cn('px-2 py-2.5 text-right tabular-nums', p.onTimeRate != null && p.onTimeRate < 0.6 && 'text-warning')}>{formatPct(p.onTimeRate)}</td>
              <td className="px-2 py-2.5 text-right tabular-nums">{formatHours(p.medianHours)}</td>
              <td className="px-2 py-2.5 text-right tabular-nums">{p.rating ? `${p.rating.toFixed(1)} ★` : '—'}</td>
            </motion.tr>
          ))}
        </tbody>
      </table>
    </div>
    </>
  );
}

export function Announcements({ base }: { base: string }) {
  const { data = [], isLoading } = useQuery({ queryKey: ['news', 'active'], queryFn: () => fetchNewsRecords(true) });
  const items = data.filter((n) => n.priority !== 'normal').slice(0, 3);
  const list = items.length ? items : data.slice(0, 3);
  return (
    <SectionCard title="Announcements" subtitle="Latest notices sent to citizens" action={<SeeAll to={`${base}/news`} />}>
      {isLoading ? (
        <div className="space-y-2">{[0, 1].map((i) => <div key={i} className="h-16 animate-pulse rounded-lg bg-muted" />)}</div>
      ) : list.length === 0 ? (
        <p className="py-6 text-center text-sm text-muted-foreground">No announcements yet.</p>
      ) : (
        <ul className="space-y-3">
          {list.map((n) => (
            <li key={n.id} className={cn('rounded-lg border-l-2 bg-muted/40 p-3',
              n.priority === 'urgent' ? 'border-destructive' : n.priority === 'important' ? 'border-warning' : 'border-border')}>
              <div className="flex items-center gap-2 text-[11px] uppercase tracking-wide text-muted-foreground">
                <Megaphone className="h-3 w-3" /> {n.priority === 'normal' ? n.category : n.priority} · {new Date(n.published_at).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })}
              </div>
              <div className="mt-1 text-sm font-medium">{n.title}</div>
              <p className="line-clamp-2 text-xs text-muted-foreground">{n.content}</p>
            </li>
          ))}
        </ul>
      )}
    </SectionCard>
  );
}
