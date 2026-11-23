import { useMemo } from 'react';
import { useQuery } from '@tanstack/react-query';
import { AlertTriangle, FileCheck, Hourglass, Inbox, RotateCcw } from 'lucide-react';
import { ComplaintCategoryChart } from '@/components/dashboard/ComplaintCategoryChart';
import { RecentActivity } from '@/components/dashboard/RecentActivity';
import { Announcements, AttentionTile, DeadlineList, Greeting, Kpi, SectionCard, SeeAll } from '@/components/dashboard/Overview';
import { useAuth } from '@/context/AuthContext';
import { fetchCertificates } from '@/lib/adminApi';
import { formatHours, formatPct, summarize, useComplaintRecords } from '@/lib/insights';

const BASE = '/gram-panchayat';

export function GramPanchayatDashboard() {
  const { user } = useAuth();
  const { data: records = [], isLoading } = useComplaintRecords('own');
  const certificates = useQuery({ queryKey: ['certificates'], queryFn: fetchCertificates });
  const s = useMemo(() => summarize(records), [records]);

  const monthStart = new Date(); monthStart.setDate(1); monthStart.setHours(0, 0, 0, 0);
  const certsThisMonth = (certificates.data?.results || []).filter((c) => new Date(c.issued_at) >= monthStart).length;
  const v = (n: number) => (isLoading ? '–' : n);

  return (
    <div className="space-y-6">
      <Greeting place={user?.panchayat_name ? `${user.panchayat_name} Gram Panchayat` : 'Gram Panchayat'} />

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <AttentionTile to={`${BASE}/complaints?view=overdue`} icon={AlertTriangle} tone="danger" label="Past deadline" value={v(s.overdue)} hint="goes to the ZP if left" />
        <AttentionTile to={`${BASE}/complaints`} icon={Hourglass} tone="warn" label="Due within 24 h" value={v(s.dueSoon)} delay={0.05} />
        <AttentionTile to={`${BASE}/complaints`} icon={Inbox} tone="info" label="Not started yet" value={v(s.notStarted)} delay={0.1} />
        <AttentionTile to={`${BASE}/complaints`} icon={RotateCcw} tone="accent" label="Reopened by citizens" value={v(s.reopened)} hint="citizen not satisfied" delay={0.15} />
      </div>

      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-5">
        <Kpi label="Open complaints" value={v(s.open)} />
        <Kpi label="Resolved, last 30 days" value={v(s.resolved30)} delay={0.04} />
        <Kpi label="Resolved on time" value={formatPct(s.onTimeRate)} hint="within the deadline, last 30 days" delay={0.08} />
        <Kpi label="Typical time to resolve" value={formatHours(s.medianHours)} hint="median, last 30 days" delay={0.12} />
        <Kpi label="Citizen rating" value={s.rating ? `${s.rating.toFixed(1)} / 5` : '—'} hint={s.ratedCount ? `${s.ratedCount} ratings` : 'no ratings yet'} delay={0.16} />
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <SectionCard className="lg:col-span-2" title="Next deadlines" subtitle="Open complaints, most urgent first" action={<SeeAll to={`${BASE}/complaints`} />}>
          {isLoading ? <div className="space-y-2">{[0, 1, 2].map((i) => <div key={i} className="h-12 animate-pulse rounded-lg bg-muted" />)}</div>
            : <DeadlineList records={records} base={BASE} />}
        </SectionCard>
        <ComplaintCategoryChart />
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <SectionCard title="Certificates" subtitle="Signed certificates issued by this office" action={<SeeAll to={`${BASE}/documents`} label="Issue" />}>
          <div className="flex items-center gap-4">
            <div className="flex h-12 w-12 items-center justify-center rounded-xl bg-success/10 text-success"><FileCheck className="h-6 w-6" /></div>
            <div>
              <div className="text-2xl font-semibold tabular-nums">{certificates.isLoading ? '–' : certsThisMonth}</div>
              <div className="text-xs text-muted-foreground">issued this month · {certificates.data?.count ?? 0} in total</div>
            </div>
          </div>
        </SectionCard>
        <div className="lg:col-span-2"><Announcements base={BASE} /></div>
      </div>

      <RecentActivity />
    </div>
  );
}
