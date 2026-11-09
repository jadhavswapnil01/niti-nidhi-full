import { useMemo, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { MapPin } from 'lucide-react';
import { ComplaintMap } from '@/components/dashboard/ComplaintMap';
import { Kpi, PlacesTable, SectionCard } from '@/components/dashboard/Overview';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { fetchLocationOptions } from '@/lib/adminApi';
import { attentionOrder, byPlace, formatHours, formatPct, summarize, useComplaintRecords } from '@/lib/insights';

export function RegionalOverview() {
  const [taluka, setTaluka] = useState('all');
  const { data: records = [], isLoading } = useComplaintRecords('district');
  const locations = useQuery({ queryKey: ['location-options'], queryFn: fetchLocationOptions, staleTime: 10 * 60_000 });

  const talukaOf = useMemo(() => Object.fromEntries((locations.data || []).map((l) => [l.id, l.taluka])), [locations.data]);
  const talukas = useMemo(() => [...new Set((locations.data || []).map((l) => l.taluka).filter(Boolean) as string[])].sort(), [locations.data]);
  const ids = useMemo(() => (taluka === 'all' ? undefined : (locations.data || []).filter((l) => l.taluka === taluka).map((l) => l.id)),
    [taluka, locations.data]);

  const selected = useMemo(() => (ids ? records.filter((c) => ids.includes(c.location)) : records), [records, ids]);
  const s = useMemo(() => summarize(selected), [selected]);
  const places = useMemo(() => byPlace(selected).sort(attentionOrder), [selected]);
  const v = (n: number) => (isLoading ? '–' : n);

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h2 className="text-2xl font-bold">Regional overview</h2>
          <p className="text-muted-foreground">How each Gram Panchayat and city area is keeping up with complaints. Read-only.</p>
        </div>
        <Select value={taluka} onValueChange={setTaluka}>
          <SelectTrigger className="w-full sm:w-[220px]"><MapPin className="mr-2 h-4 w-4" /><SelectValue /></SelectTrigger>
          <SelectContent>
            <SelectItem value="all">Whole district</SelectItem>
            {talukas.map((t) => <SelectItem key={t} value={t}>{t} taluka</SelectItem>)}
          </SelectContent>
        </Select>
      </div>

      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
        <Kpi label="Complaints" value={v(s.total)} />
        <Kpi label="Open" value={v(s.open)} delay={0.03} />
        <Kpi label="Past deadline" value={<span className={s.overdue ? 'text-destructive' : undefined}>{v(s.overdue)}</span>} delay={0.06} />
        <Kpi label="Resolved on time" value={formatPct(s.onTimeRate)} hint="last 30 days" delay={0.09} />
        <Kpi label="Typical time to resolve" value={formatHours(s.medianHours)} hint="median, last 30 days" delay={0.12} />
        <Kpi label="Citizen rating" value={s.rating ? `${s.rating.toFixed(1)} / 5` : '—'} hint={s.ratedCount ? `${s.ratedCount} ratings` : undefined} delay={0.15} />
      </div>

      <ComplaintMap scope="district" only={ids} />

      <SectionCard title="All places" subtitle="Sorted with the ones falling behind first">
        {isLoading ? <div className="h-48 animate-pulse rounded-lg bg-muted" /> : <PlacesTable places={places} taluka={talukaOf} />}
      </SectionCard>
    </div>
  );
}
