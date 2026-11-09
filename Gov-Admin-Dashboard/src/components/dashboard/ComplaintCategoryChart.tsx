import { useMemo } from 'react';
import { motion } from 'framer-motion';
import { isOpen, Scope, useComplaintRecords } from '@/lib/insights';

interface ComplaintCategoryChartProps {
  isUrban?: boolean;
  scope?: Scope;
}

const LABEL: Record<string, string> = {
  water_supply: 'Water supply', sanitation: 'Sanitation', electricity: 'Electricity', roads: 'Roads', healthcare: 'Healthcare',
  education: 'Education', agriculture: 'Agriculture', public_safety: 'Public safety', welfare_schemes: 'Welfare schemes',
  land_disputes: 'Land disputes',
};

// One bar per category: dark part = still open, light part = resolved.
export function ComplaintCategoryChart({ isUrban, scope = 'own' }: ComplaintCategoryChartProps) {
  const { data: complaints = [], isLoading } = useComplaintRecords(scope);

  const rows = useMemo(() => {
    const list = isUrban === undefined ? complaints : complaints.filter((c) => c.is_urban === isUrban);
    const by = new Map<string, { total: number; open: number }>();
    list.forEach((c) => {
      const r = by.get(c.category) || { total: 0, open: 0 };
      r.total += 1;
      if (isOpen(c)) r.open += 1;
      by.set(c.category, r);
    });
    const max = Math.max(1, ...[...by.values()].map((r) => r.total));
    return [...by.entries()].map(([id, r]) => ({ id, label: LABEL[id] ?? id, ...r, max })).sort((a, b) => b.open - a.open || b.total - a.total);
  }, [complaints, isUrban]);

  return (
    <div className="dashboard-section h-full">
      <div className="mb-4">
        <h3 className="font-semibold">Complaints by category</h3>
        <p className="text-xs text-muted-foreground">Dark = still open · light = resolved</p>
      </div>
      {isLoading ? (
        <div className="space-y-3">{[0, 1, 2, 3].map((i) => <div key={i} className="h-7 animate-pulse rounded bg-muted" />)}</div>
      ) : rows.length === 0 ? (
        <p className="py-6 text-center text-sm text-muted-foreground">No complaints yet</p>
      ) : (
        <ul className="space-y-3.5">
          {rows.map((r, i) => (
            <li key={r.id}>
              <div className="mb-1 flex items-baseline justify-between gap-2 text-sm">
                <span className="truncate">{r.label}</span>
                <span className="shrink-0 tabular-nums text-muted-foreground">
                  {r.open > 0 && <span className="font-medium text-foreground">{r.open} open</span>}{r.open > 0 && ' · '}{r.total}
                </span>
              </div>
              <div className="h-2 overflow-hidden rounded-full bg-muted">
                <motion.div className="flex h-full" initial={{ width: 0 }} animate={{ width: `${(r.total / r.max) * 100}%` }}
                  transition={{ duration: 0.6, delay: i * 0.05, ease: 'easeOut' }}>
                  <div className="h-full bg-primary" style={{ width: `${(r.open / r.total) * 100}%` }} />
                  <div className="h-full flex-1 bg-primary/25" />
                </motion.div>
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
