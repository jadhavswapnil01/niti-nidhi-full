// Figures officials act on, computed from the complaint records the API returns.
import { useQuery } from '@tanstack/react-query';
import { ComplaintRecord, fetchComplaintRecords } from './adminApi';

export const HOUR = 3600_000;
const DAY = 24 * HOUR;

export type Scope = 'own' | 'district';

// 'own' = complaints this office handles; 'district' = every panchayat's (ZP oversight, read-only)
export const useComplaintRecords = (scope: Scope = 'own') =>
  useQuery({
    queryKey: ['complaint-records', scope],
    queryFn: () => fetchComplaintRecords(scope === 'district' ? 'district' : undefined),
    refetchInterval: 60_000,
  });

export const isOpen = (c: ComplaintRecord) => c.status !== 'resolved';
export const isOverdue = (c: ComplaintRecord, now: number) => isOpen(c) && !!c.due_at && new Date(c.due_at).getTime() < now;
export const isDueSoon = (c: ComplaintRecord, now: number) => {
  if (!isOpen(c) || !c.due_at) return false;
  const left = new Date(c.due_at).getTime() - now;
  return left >= 0 && left < DAY;
};

const median = (xs: number[]) => {
  if (!xs.length) return null;
  const s = [...xs].sort((a, b) => a - b);
  const m = Math.floor(s.length / 2);
  return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2;
};

export interface Summary {
  total: number;
  open: number;
  overdue: number;
  dueSoon: number;
  notStarted: number;
  reopened: number;
  resolved30: number;
  onTimeRate: number | null; // share of the last 30 days' resolutions that met their deadline
  medianHours: number | null; // typical time to resolve over the last 30 days
  rating: number | null;
  ratedCount: number;
}

export function summarize(records: ComplaintRecord[], now = Date.now()): Summary {
  const since = now - 30 * DAY;
  const recent = records.filter((c) => c.status === 'resolved' && c.resolved_at && new Date(c.resolved_at).getTime() >= since);
  const withDeadline = recent.filter((c) => c.due_at);
  const rated = records.filter((c) => c.feedback_rating);
  return {
    total: records.length,
    open: records.filter(isOpen).length,
    overdue: records.filter((c) => isOverdue(c, now)).length,
    dueSoon: records.filter((c) => isDueSoon(c, now)).length,
    notStarted: records.filter((c) => c.status === 'pending').length,
    reopened: records.filter((c) => isOpen(c) && c.reopened_count > 0).length,
    resolved30: recent.length,
    onTimeRate: withDeadline.length
      ? withDeadline.filter((c) => new Date(c.resolved_at!) <= new Date(c.due_at!)).length / withDeadline.length
      : null,
    medianHours: median(recent.map((c) => (new Date(c.resolved_at!).getTime() - new Date(c.created_at).getTime()) / HOUR)),
    rating: rated.length ? rated.reduce((n, c) => n + (c.feedback_rating || 0), 0) / rated.length : null,
    ratedCount: rated.length,
  };
}

export interface PlaceSummary extends Summary { id: string; name: string }

export function byPlace(records: ComplaintRecord[], now = Date.now()): PlaceSummary[] {
  const groups = new Map<string, ComplaintRecord[]>();
  records.forEach((c) => groups.set(c.location, [...(groups.get(c.location) || []), c]));
  return [...groups.entries()].map(([id, rows]) => ({ id, name: rows[0].location_name, ...summarize(rows, now) }));
}

// most urgent first: past deadline, then open load, then slow resolution
export const attentionOrder = (a: Summary, b: Summary) =>
  b.overdue - a.overdue || b.open - a.open || (a.onTimeRate ?? 1) - (b.onTimeRate ?? 1);

export const formatHours = (h: number | null) => {
  if (h == null) return '—';
  if (h < 1) return `${Math.max(1, Math.round(h * 60))} min`;
  if (h < 48) return `${Math.round(h)} h`;
  return `${(h / 24).toFixed(h < 240 ? 1 : 0)} days`;
};
export const formatPct = (x: number | null) => (x == null ? '—' : `${Math.round(x * 100)}%`);
