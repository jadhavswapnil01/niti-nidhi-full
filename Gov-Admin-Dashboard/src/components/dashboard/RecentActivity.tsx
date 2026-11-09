import { useQuery } from '@tanstack/react-query';
import { motion } from 'framer-motion';
import { Activity, Award, Briefcase, FileCheck, FileText, Newspaper, Phone, type LucideIcon } from 'lucide-react';
import { apiFetch } from '@/lib/api';
import { cn } from '@/lib/utils';

interface UserActivity {
  id: string;
  user_username: string;
  action: string;
  description: string;
  module: 'complaints' | 'documents' | 'vacancies' | 'schemes' | 'news' | 'campaigns';
  timestamp: string;
}

const MODULE: Record<UserActivity['module'], { icon: LucideIcon; tone: string }> = {
  complaints: { icon: FileText, tone: 'text-primary bg-primary/10' },
  documents: { icon: FileCheck, tone: 'text-success bg-success/10' },
  vacancies: { icon: Briefcase, tone: 'text-violet-600 bg-violet-500/10' },
  schemes: { icon: Award, tone: 'text-accent bg-accent/10' },
  news: { icon: Newspaper, tone: 'text-pink-600 bg-pink-500/10' },
  campaigns: { icon: Phone, tone: 'text-sky-600 bg-sky-500/10' },
};

const ago = (iso: string) => {
  const mins = Math.round((Date.now() - new Date(iso).getTime()) / 60000);
  if (mins < 1) return 'just now';
  if (mins < 60) return `${mins} min ago`;
  if (mins < 1440) return `${Math.round(mins / 60)} h ago`;
  return new Date(iso).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' });
};

// The office's own recent actions (the ZP sees everyone's).
export function RecentActivity() {
  const { data = [], isLoading, isError } = useQuery({
    queryKey: ['activities'],
    queryFn: async () => {
      const d = await apiFetch<{ results?: UserActivity[] } | UserActivity[]>('/activities/?ordering=-timestamp');
      return (Array.isArray(d) ? d : d.results || []).slice(0, 8);
    },
    refetchInterval: 60_000,
  });

  return (
    <section className="dashboard-section">
      <div className="mb-4 flex items-center gap-2">
        <Activity className="h-4 w-4 text-primary" />
        <h3 className="font-semibold">Recent activity</h3>
      </div>
      {isLoading ? (
        <div className="space-y-2">{[0, 1, 2].map((i) => <div key={i} className="h-12 animate-pulse rounded-lg bg-muted" />)}</div>
      ) : isError ? (
        <p className="py-6 text-center text-sm text-destructive">Could not load activity.</p>
      ) : data.length === 0 ? (
        <p className="py-6 text-center text-sm text-muted-foreground">Nothing yet. Actions like resolving complaints show up here.</p>
      ) : (
        <ul className="space-y-1">
          {data.map((a, i) => {
            const m = MODULE[a.module] || { icon: Activity, tone: 'text-muted-foreground bg-muted' };
            return (
              <motion.li key={a.id} initial={{ opacity: 0, x: -6 }} animate={{ opacity: 1, x: 0, transition: { delay: i * 0.03 } }}
                className="flex items-start gap-3 rounded-lg px-1 py-2">
                <span className={cn('flex h-8 w-8 shrink-0 items-center justify-center rounded-lg', m.tone)}><m.icon className="h-4 w-4" /></span>
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-sm">{a.description || a.action}</span>
                  <span className="block text-xs text-muted-foreground">{a.user_username} · {ago(a.timestamp)}</span>
                </span>
              </motion.li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
