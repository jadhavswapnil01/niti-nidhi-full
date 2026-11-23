import { useMemo } from 'react';
import { useQuery } from '@tanstack/react-query';
import { AlertTriangle, ArrowUpRight, Radar, Timer } from 'lucide-react';
import { ComplaintCategoryChart } from '@/components/dashboard/ComplaintCategoryChart';
import { ComplaintMap } from '@/components/dashboard/ComplaintMap';
import { RecentActivity } from '@/components/dashboard/RecentActivity';
import {
  Announcements, AttentionTile, DeadlineList, Greeting, Kpi, PlacesTable, SectionCard, SeeAll,
} from '@/components/dashboard/Overview';
import { fetchScheduler } from '@/lib/adminApi';
import { attentionOrder, byPlace, formatHours, formatPct, summarize, useComplaintRecords } from '@/lib/insights';

const BASE = '/zilla-parishad';

export function ZillaParishadDashboard() {
  // what the ZP handles itself, and every panchayat's complaints for oversight
  const own = useComplaintRecords('own');
  const district = useComplaintRecords('district');
  const scheduler = useQuery({ queryKey: ['scheduler'], queryFn: fetchScheduler, refetchInterval: 60_000 });

  const mine = useMemo(() => summarize(own.data || []), [own.data]);
  const all = useMemo(() => summarize(district.data || []), [district.data]);
  const places = useMemo(() => byPlace(district.data || []).sort(attentionOrder), [district.data]);
  const escalated = (own.data || []).filter((c) => c.escalated_to && c.status !== 'resolved');
  const lagging = places.filter((p) => p.overdue > 0).length;
  const v = (loading: boolean, n: number) => (loading ? '–' : n);

  return (
    <div className="space-y-6">
      <Greeting place="Zilla Parishad · Pune district" />

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <AttentionTile to={`${BASE}/complaints`} icon={ArrowUpRight} tone="danger" label="Escalated to you" value={v(own.isLoading, escalated.length)} hint="still open" />
        <AttentionTile to={`${BASE}/complaints?view=overdue`} icon={Timer} tone="warn" label="Yours past deadline" value={v(own.isLoading, mine.overdue)} delay={0.05} />
        <AttentionTile to={`${BASE}/regional`} icon={AlertTriangle} tone="accent" label="Places running late" value={v(district.isLoading, lagging)} hint={`${all.overdue} late complaints in all`} delay={0.1} />
        <AttentionTile to={`${BASE}/scheme-watch`} icon={Radar} tone="info" label="New schemes to review" value={scheduler.data?.leads_waiting ?? '–'} hint="in Scheme Watch" delay={0.15} />
      </div>

      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-5">
        <Kpi label="Open across the district" value={v(district.isLoading, all.open)} />
        <Kpi label="Resolved, last 30 days" value={v(district.isLoading, all.resolved30)} delay={0.04} />
        <Kpi label="Resolved on time" value={formatPct(all.onTimeRate)} hint="district, last 30 days" delay={0.08} />
        <Kpi label="Typical time to resolve" value={formatHours(all.medianHours)} hint="median, last 30 days" delay={0.12} />
        <Kpi label="Citizen rating" value={all.rating ? `${all.rating.toFixed(1)} / 5` : '—'} hint={all.ratedCount ? `${all.ratedCount} ratings` : 'no ratings yet'} delay={0.16} />
      </div>

      <SectionCard title="Places needing attention" subtitle="Every Gram Panchayat and city area, the ones falling behind first" action={<SeeAll to={`${BASE}/regional`} label="All places" />}>
        {district.isLoading ? <div className="h-40 animate-pulse rounded-lg bg-muted" /> : <PlacesTable places={places} limit={6} />}
      </SectionCard>

      <ComplaintMap scope="district" />

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <SectionCard className="lg:col-span-2" title="Your next deadlines" subtitle="City complaints and escalations handled by the ZP" action={<SeeAll to={`${BASE}/complaints`} />}>
          {own.isLoading ? <div className="space-y-2">{[0, 1, 2].map((i) => <div key={i} className="h-12 animate-pulse rounded-lg bg-muted" />)}</div>
            : <DeadlineList records={own.data || []} base={BASE} />}
        </SectionCard>
        <ComplaintCategoryChart scope="district" />
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <Announcements base={BASE} />
        <RecentActivity />
      </div>
    </div>
  );
}
