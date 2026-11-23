import { Suspense, useEffect, useMemo, useState } from 'react';
import { Link, Outlet, useLocation, useNavigate } from 'react-router-dom';
import { motion, MotionConfig } from 'framer-motion';
import {
  Bell, Briefcase, CheckCheck, ChevronsLeft, FileCheck, FileText, KeyRound, LayoutDashboard, LogOut,
  MapPin, Megaphone, Menu, Phone, Radar, Trash2, UserCog, Users, X,
} from 'lucide-react';
import { SetPasswordDialog } from '@/components/account/SetPasswordDialog';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { toast } from 'sonner';
import { cn } from '@/lib/utils';
import { apiFetch } from '@/lib/api';
import { fetchScheduler } from '@/lib/adminApi';
import { useAuth } from '@/context/AuthContext';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { ScrollArea } from '@/components/ui/scroll-area';
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle, SheetTrigger } from '@/components/ui/sheet';
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip';

interface DashboardLayoutProps {
  type: 'gram_panchayat' | 'zilla_parishad';
}

interface Notification {
  id: string;
  title: string;
  message: string;
  notification_type: 'complaint_update' | 'document_ready' | 'job_alert' | 'scheme_announcement' | 'news' | 'general';
  is_read: boolean;
  related_type?: string | null;
  related_object_id?: string | null;
  created_at: string;
}

type NavItem = { icon: typeof Bell; label: string; path: string; badge?: 'leads' };
type NavGroup = { title: string; items: NavItem[] };

const navFor = (type: DashboardLayoutProps['type']): NavGroup[] => {
  const base = type === 'gram_panchayat' ? '/gram-panchayat' : '/zilla-parishad';
  const overview: NavItem[] = [{ icon: LayoutDashboard, label: 'Dashboard', path: base }];
  if (type === 'zilla_parishad') overview.push({ icon: MapPin, label: 'Regional overview', path: `${base}/regional` });
  return [
    { title: 'Overview', items: overview },
    {
      title: 'Citizen services',
      items: [
        { icon: FileText, label: 'Complaints', path: `${base}/complaints` },
        { icon: FileCheck, label: 'Certificates', path: `${base}/documents` },
        { icon: Users, label: 'Schemes', path: `${base}/schemes` },
        { icon: Radar, label: 'Scheme Watch', path: `${base}/scheme-watch`, badge: 'leads' },
      ],
    },
    {
      title: 'Outreach',
      items: [
        { icon: Megaphone, label: 'News & updates', path: `${base}/news` },
        { icon: Briefcase, label: 'Vacancies', path: `${base}/vacancies` },
        { icon: Phone, label: 'Bulk calling', path: `${base}/bulk-calling` },
      ],
    },
    ...(type === 'zilla_parishad'
      ? [{ title: 'Administration', items: [{ icon: UserCog, label: 'Panchayat accounts', path: `${base}/panchayat-accounts` }] }]
      : []),
  ];
};

const NOTE_STYLE: Record<string, { icon: typeof Bell; tone: string }> = {
  complaint_update: { icon: FileText, tone: 'text-primary bg-primary/10' },
  document_ready: { icon: FileCheck, tone: 'text-success bg-success/10' },
  job_alert: { icon: Briefcase, tone: 'text-violet-600 bg-violet-500/10' },
  scheme_announcement: { icon: Radar, tone: 'text-accent bg-accent/10' },
  news: { icon: Megaphone, tone: 'text-pink-600 bg-pink-500/10' },
  general: { icon: Bell, tone: 'text-muted-foreground bg-muted' },
};

// Where a notification should take the admin.
const targetFor = (n: Notification, base: string) => {
  switch (n.related_type) {
    case 'complaint': return `${base}/complaints?open=${n.related_object_id}`;
    case 'scheme': return `${base}/schemes`;
    case 'issueddocument': return `${base}/documents`;
    case 'newsitem': return `${base}/news`;
    case 'jobvacancy': return `${base}/vacancies`;
    case 'bulkcallingcampaign': return `${base}/bulk-calling`;
  }
  if (n.notification_type === 'scheme_announcement') return `${base}/scheme-watch`;
  return null;
};

const timeAgo = (iso: string) => {
  const mins = Math.round((Date.now() - new Date(iso).getTime()) / 60000);
  if (mins < 1) return 'just now';
  if (mins < 60) return `${mins} min ago`;
  if (mins < 24 * 60) return `${Math.round(mins / 60)} h ago`;
  return new Date(iso).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' });
};

const PageSkeleton = () => (
  <div className="space-y-6" aria-busy="true" aria-label="Loading">
    <div className="h-8 w-56 animate-pulse rounded-md bg-muted" />
    <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">{[0, 1, 2, 3].map((i) => <div key={i} className="h-[72px] animate-pulse rounded-xl bg-muted" />)}</div>
    <div className="h-64 animate-pulse rounded-xl bg-muted" />
  </div>
);

const readCollapsed = () => {
  try { return localStorage.getItem('sidebarCollapsed') === '1'; } catch { return false; }
};

export function DashboardLayout({ type }: DashboardLayoutProps) {
  const { user, logout, refresh } = useAuth();
  const location = useLocation();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [collapsed, setCollapsed] = useState(readCollapsed);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [notificationOpen, setNotificationOpen] = useState(false);
  const [passwordOpen, setPasswordOpen] = useState(false);
  const mustChange = !!user?.must_change_password;

  const base = type === 'gram_panchayat' ? '/gram-panchayat' : '/zilla-parishad';
  const groups = useMemo(() => navFor(type), [type]);
  const allItems = groups.flatMap((g) => g.items);
  const current = [...allItems].sort((a, b) => b.path.length - a.path.length)
    .find((i) => location.pathname === i.path || location.pathname.startsWith(`${i.path}/`));

  const displayName = [user?.first_name, user?.last_name].filter(Boolean).join(' ') || user?.username || 'Admin';
  const initials = displayName.split(/\s+/).map((p) => p[0]).join('').slice(0, 2).toUpperCase();
  const roleLabel = type === 'gram_panchayat' ? 'Gram Panchayat admin' : 'District officer (ZP)';
  const place = user?.panchayat_name || (type === 'gram_panchayat' ? 'Gram Panchayat' : 'Pune District, Maharashtra');

  useEffect(() => setMobileOpen(false), [location.pathname]);
  useEffect(() => {
    try { localStorage.setItem('sidebarCollapsed', collapsed ? '1' : '0'); } catch { /* storage blocked */ }
  }, [collapsed]);

  const scheduler = useQuery({ queryKey: ['scheduler'], queryFn: fetchScheduler, refetchInterval: 60000, retry: false });
  const badges = { leads: scheduler.data?.leads_waiting ?? 0 };

  const { data: notifications = [], isLoading: notificationsLoading } = useQuery<Notification[]>({
    queryKey: ['notifications'],
    queryFn: async () => {
      const data = await apiFetch<{ results?: Notification[] } | Notification[]>('/notifications/?page_size=50');
      return Array.isArray(data) ? data : data.results || [];
    },
    refetchInterval: 30000,
  });
  const unreadCount = notifications.filter((n) => !n.is_read).length;

  const markRead = useMutation({
    mutationFn: (id: string) => apiFetch(`/notifications/${id}/mark_read/`, { method: 'POST' }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['notifications'] }),
  });
  const markAll = useMutation({
    mutationFn: () => apiFetch('/notifications/mark_all_read/', { method: 'POST' }),
    onSuccess: () => { queryClient.invalidateQueries({ queryKey: ['notifications'] }); toast.success('All caught up'); },
  });
  const remove = useMutation({
    mutationFn: (id: string) => apiFetch(`/notifications/${id}/`, { method: 'DELETE' }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['notifications'] }),
  });

  const openNotification = (n: Notification) => {
    if (!n.is_read) markRead.mutate(n.id);
    const to = targetFor(n, base);
    if (to) { setNotificationOpen(false); navigate(to); }
  };

  const handleLogout = () => {
    logout();
    queryClient.clear();
    navigate('/login', { replace: true });
  };

  const navLink = (item: NavItem, compact: boolean, scope: string) => {
    const active = current?.path === item.path;
    const count = item.badge ? badges[item.badge] : 0;
    const link = (
      <Link key={item.path} to={item.path} aria-current={active ? 'page' : undefined}
        className={cn('nav-link relative', active && 'nav-link-active', compact && 'justify-center px-0')}>
        {active && (
          <motion.span layoutId={`nav-active-${scope}`} className="absolute inset-0 rounded-lg bg-sidebar-accent"
            transition={{ type: 'spring', stiffness: 500, damping: 40 }}>
            <span className="absolute bottom-2 left-0 top-2 w-[3px] rounded-r bg-sidebar-primary" />
          </motion.span>
        )}
        <item.icon className="relative h-5 w-5 shrink-0" />
        {!compact && <span className="relative flex-1 truncate">{item.label}</span>}
        {count > 0 && (
          <span className={cn('relative rounded-full bg-sidebar-primary text-[10px] font-semibold text-sidebar-primary-foreground',
            compact ? 'absolute right-2 top-1 h-4 min-w-4 px-1 leading-4' : 'px-1.5 py-0.5')}>
            {count > 99 ? '99+' : count}
          </span>
        )}
      </Link>
    );
    if (!compact) return link;
    return (
      <Tooltip key={item.path} delayDuration={150}>
        <TooltipTrigger asChild>{link}</TooltipTrigger>
        <TooltipContent side="right">{item.label}{count > 0 ? ` (${count})` : ''}</TooltipContent>
      </Tooltip>
    );
  };

  const sidebarBody = (compact: boolean, scope: string) => (
    <>
      <div className={cn('flex h-16 items-center gap-3 border-b border-sidebar-border px-4', compact && 'justify-center px-0')}>
        <img src="/logo.svg" alt="" className="h-9 w-9 shrink-0 rounded-lg ring-1 ring-white/15" />
        {!compact && (
          <div className="min-w-0 leading-tight">
            <div className="text-sm font-bold text-sidebar-foreground">NitiNidhi</div>
            <div className="text-xs text-sidebar-foreground/60">{type === 'gram_panchayat' ? 'Gram Panchayat' : 'Zilla Parishad'}</div>
          </div>
        )}
      </div>

      <nav className="flex-1 space-y-5 overflow-y-auto px-3 py-4" aria-label="Main">
        {groups.map((g) => (
          <div key={g.title} className="space-y-1">
            {!compact
              ? <div className="px-3 pb-1 text-[11px] font-medium uppercase tracking-wider text-sidebar-foreground/45">{g.title}</div>
              : <div className="mx-auto mb-2 h-px w-6 bg-sidebar-border" />}
            {g.items.map((item) => navLink(item, compact, scope))}
          </div>
        ))}
      </nav>

      <div className={cn('border-t border-sidebar-border p-3', compact && 'flex flex-col items-center gap-2')}>
        <div className={cn('flex items-center gap-3 rounded-lg p-2', compact && 'p-0')}>
          <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-sidebar-primary text-sm font-semibold text-sidebar-primary-foreground">
            {initials}
          </div>
          {!compact && (
            <div className="min-w-0 flex-1">
              <p className="truncate text-sm font-medium text-sidebar-foreground">{displayName}</p>
              <p className="truncate text-xs text-sidebar-foreground/60">{roleLabel}</p>
            </div>
          )}
          {!compact && (
            <Button variant="ghost" size="icon" aria-label="Change password" title="Change password" onClick={() => setPasswordOpen(true)}
              className="h-8 w-8 text-sidebar-foreground/80 hover:bg-sidebar-accent hover:text-sidebar-foreground">
              <KeyRound className="h-4 w-4" />
            </Button>
          )}
          {!compact && (
            <Button variant="ghost" size="icon" aria-label="Log out" onClick={handleLogout}
              className="h-8 w-8 text-sidebar-foreground/80 hover:bg-sidebar-accent hover:text-sidebar-foreground">
              <LogOut className="h-4 w-4" />
            </Button>
          )}
        </div>
        {compact && (
          <Tooltip delayDuration={150}>
            <TooltipTrigger asChild>
              <Button variant="ghost" size="icon" aria-label="Log out" onClick={handleLogout}
                className="h-8 w-8 text-sidebar-foreground/80 hover:bg-sidebar-accent hover:text-sidebar-foreground">
                <LogOut className="h-4 w-4" />
              </Button>
            </TooltipTrigger>
            <TooltipContent side="right">Log out</TooltipContent>
          </Tooltip>
        )}
      </div>
    </>
  );

  return (
    <MotionConfig reducedMotion="user">
      {/* h-dvh: the visible height on phones (h-screen would hide the bottom behind the browser's address bar) */}
      <div className="flex h-dvh bg-background">
        {/* desktop sidebar */}
        <aside className={cn('relative hidden shrink-0 flex-col bg-sidebar transition-[width] duration-300 ease-out lg:flex',
          collapsed ? 'w-[76px]' : 'w-64')}>
          {sidebarBody(collapsed, 'desktop')}
          <button type="button" onClick={() => setCollapsed((c) => !c)} aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
            className="absolute -right-3 top-[52px] z-10 flex h-6 w-6 items-center justify-center rounded-full border bg-card text-muted-foreground shadow-sm transition-colors hover:text-foreground">
            <ChevronsLeft className={cn('h-3.5 w-3.5 transition-transform duration-300', collapsed && 'rotate-180')} />
          </button>
        </aside>

        {/* mobile drawer */}
        <div className={cn('fixed inset-0 z-40 bg-black/40 backdrop-blur-[1px] transition-opacity lg:hidden',
          mobileOpen ? 'opacity-100' : 'pointer-events-none opacity-0')} onClick={() => setMobileOpen(false)} aria-hidden />
        {/* closed: hidden once it has slid away, so its links are not reachable by keyboard or screen readers */}
        <aside className={cn('fixed inset-y-0 left-0 z-50 flex w-72 max-w-[85vw] flex-col bg-sidebar shadow-xl transition-[transform,visibility] duration-300 ease-out lg:hidden',
          mobileOpen ? 'visible translate-x-0' : 'invisible -translate-x-full')} aria-hidden={!mobileOpen}>
          <Button variant="ghost" size="icon" aria-label="Close menu" onClick={() => setMobileOpen(false)}
            className="absolute right-2 top-3 text-sidebar-foreground hover:bg-sidebar-accent">
            <X className="h-5 w-5" />
          </Button>
          {sidebarBody(false, 'mobile')}
        </aside>

        <div className="flex min-w-0 flex-1 flex-col">
          <header className="flex h-16 shrink-0 items-center justify-between gap-3 border-b bg-card/80 px-4 backdrop-blur sm:px-6">
            <div className="flex min-w-0 items-center gap-3">
              <Button variant="ghost" size="icon" className="lg:hidden" aria-label="Open menu" onClick={() => setMobileOpen(true)}>
                <Menu className="h-5 w-5" />
              </Button>
              <div className="min-w-0">
                <h1 className="truncate font-semibold text-foreground">{current?.label ?? 'Dashboard'}</h1>
                <p className="truncate text-xs text-muted-foreground">{place}</p>
              </div>
            </div>

            <Sheet open={notificationOpen} onOpenChange={setNotificationOpen}>
              <SheetTrigger asChild>
                <Button variant="ghost" size="icon" className="relative" aria-label={`Notifications${unreadCount ? `, ${unreadCount} unread` : ''}`}>
                  <Bell className="h-5 w-5" />
                  {unreadCount > 0 && (
                    <motion.span key={unreadCount} initial={{ scale: 0.4 }} animate={{ scale: 1 }}
                      className="absolute right-1 top-1 flex h-4 min-w-4 items-center justify-center rounded-full bg-destructive px-1 text-[10px] text-destructive-foreground">
                      {unreadCount > 9 ? '9+' : unreadCount}
                    </motion.span>
                  )}
                </Button>
              </SheetTrigger>
              <SheetContent className="flex w-full flex-col sm:max-w-md">
                <SheetHeader>
                  <SheetTitle className="flex items-center gap-2">
                    Notifications {unreadCount > 0 && <Badge variant="destructive">{unreadCount} new</Badge>}
                  </SheetTitle>
                  <SheetDescription>New complaints, scheme leads and system alerts.</SheetDescription>
                </SheetHeader>
                {unreadCount > 0 && (
                  <Button variant="outline" size="sm" className="mt-2 self-start" onClick={() => markAll.mutate()}>
                    <CheckCheck className="mr-2 h-4 w-4" /> Mark all as read
                  </Button>
                )}
                <ScrollArea className="-mx-2 mt-2 flex-1 px-2">
                  {notificationsLoading ? (
                    <div className="space-y-2">{[0, 1, 2, 3].map((i) => <div key={i} className="h-20 animate-pulse rounded-lg bg-muted" />)}</div>
                  ) : notifications.length ? (
                    <div className="space-y-2 pb-4">
                      {notifications.map((n, i) => {
                        const style = NOTE_STYLE[n.notification_type] || NOTE_STYLE.general;
                        return (
                          <motion.div key={n.id} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0, transition: { delay: Math.min(i * 0.03, 0.25) } }}
                            className={cn('group flex cursor-pointer items-start gap-3 rounded-lg border p-3 transition-colors hover:bg-muted/50',
                              n.is_read ? 'border-border' : 'border-primary/20 bg-primary/5')}
                            onClick={() => openNotification(n)}>
                            <div className={cn('shrink-0 rounded-lg p-2', style.tone)}><style.icon className="h-4 w-4" /></div>
                            <div className="min-w-0 flex-1">
                              <div className="flex items-start gap-2">
                                <h4 className="flex-1 text-sm font-medium leading-snug">{n.title}</h4>
                                {!n.is_read && <span className="mt-1.5 h-2 w-2 shrink-0 rounded-full bg-primary" />}
                              </div>
                              <p className="mt-0.5 line-clamp-2 text-xs text-muted-foreground">{n.message}</p>
                              <p className="mt-1 text-[11px] text-muted-foreground">{timeAgo(n.created_at)}</p>
                            </div>
                            {/* touch screens have no hover: the button stays visible there */}
                            <button type="button" aria-label="Delete notification"
                              className="-m-1 shrink-0 rounded p-2 text-muted-foreground transition-opacity hover:text-destructive focus:opacity-100 [@media(hover:hover)]:opacity-0 [@media(hover:hover)]:group-hover:opacity-100"
                              onClick={(e) => { e.stopPropagation(); remove.mutate(n.id); }}>
                              <Trash2 className="h-3.5 w-3.5" />
                            </button>
                          </motion.div>
                        );
                      })}
                    </div>
                  ) : (
                    <div className="flex flex-col items-center py-16 text-center">
                      <Bell className="mb-3 h-10 w-10 text-muted-foreground/30" />
                      <p className="text-sm font-medium">No notifications</p>
                      <p className="mt-1 text-xs text-muted-foreground">You're all caught up.</p>
                    </div>
                  )}
                </ScrollArea>
              </SheetContent>
            </Sheet>
          </header>

          <main className="flex-1 overflow-auto">
            <motion.div key={location.pathname} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.25, ease: 'easeOut' }} className="mx-auto w-full max-w-[1440px] p-4 sm:p-6 lg:p-8">
              <Suspense fallback={<PageSkeleton />}>
                <Outlet />
              </Suspense>
            </motion.div>
          </main>
        </div>
      </div>
      {user && (
        <SetPasswordDialog user={user} open={mustChange || passwordOpen} required={mustChange}
          onClose={() => setPasswordOpen(false)} onChanged={() => { setPasswordOpen(false); refresh(); }} />
      )}
    </MotionConfig>
  );
}
