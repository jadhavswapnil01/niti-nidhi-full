import { useEffect, useMemo, useRef, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { CircleMarker, MapContainer, Popup, TileLayer, Tooltip, useMap } from 'react-leaflet';
import type { LatLngBoundsExpression } from 'leaflet';
import 'leaflet/dist/leaflet.css';
import { MapPin, Move } from 'lucide-react';
import { ComplaintRecord, fetchLocationOptions } from '@/lib/adminApi';
import { Scope, useComplaintRecords } from '@/lib/insights';
import { cn } from '@/lib/utils';

interface ComplaintMapProps {
  filterType?: 'all' | 'urban' | 'rural';
  scope?: Scope;
  only?: string[]; // limit to these location ids (e.g. one taluka)
}

// colours match the theme tokens (destructive / warning / primary / success)
const TONE = {
  overdue: { color: 'hsl(0 72% 51%)', label: 'Past deadline' },
  urgent: { color: 'hsl(38 92% 50%)', label: 'High priority open' },
  open: { color: 'hsl(220 70% 35%)', label: 'Open' },
  clear: { color: 'hsl(142 76% 36%)', label: 'All resolved' },
} as const;
type Tone = keyof typeof TONE;

type Place = {
  id: string; name: string; lat: number; lng: number; taluka: string | null;
  open: ComplaintRecord[]; overdue: number; resolved: number; tone: Tone;
};

// OpenStreetMap's own tiles: free with attribution for light use like an office dashboard. Their usage policy needs
// a Referer, so tiles are asked for with our site address (the server's Referrer-Policy says the same). If OSM's
// tiles cannot be loaded at all, the map switches to CARTO's free basemap (same OpenStreetMap data).
// For heavy use point VITE_MAP_TILE_URL at your own or a paid tile server.
const TILES = {
  osm: {
    url: import.meta.env.VITE_MAP_TILE_URL || 'https://tile.openstreetmap.org/{z}/{x}/{y}.png',
    subdomains: 'abc',
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
  },
  carto: {
    url: 'https://{s}.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}{r}.png',
    subdomains: 'abcd',
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors &copy; <a href="https://carto.com/attributions">CARTO</a>',
  },
} as const;

function Tiles() {
  const [source, setSource] = useState<keyof typeof TILES>('osm');
  const seen = useRef({ loaded: 0, failed: 0 });
  const tiles = TILES[source];
  return (
    <TileLayer key={source} url={tiles.url} subdomains={tiles.subdomains} maxZoom={19} attribution={tiles.attribution}
      referrerPolicy="strict-origin-when-cross-origin"
      eventHandlers={{
        tileload: () => { seen.current.loaded += 1; },
        tileerror: () => {
          seen.current.failed += 1;
          if (source === 'osm' && seen.current.loaded === 0 && seen.current.failed >= 4) setSource('carto');
        },
      }} />
  );
}

const PUNE: LatLngBoundsExpression = [[18.1, 73.3], [19.25, 75.1]];

function FitToPlaces({ places }: { places: Place[] }) {
  const map = useMap();
  const key = places.map((p) => p.id).join();
  useEffect(() => {
    if (!places.length) return;
    if (places.length === 1) map.setView([places[0].lat, places[0].lng], 12);
    else map.fitBounds(places.map((p) => [p.lat, p.lng]) as LatLngBoundsExpression, { padding: [36, 36], maxZoom: 12 });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, map]);
  return null;
}

// Touch screens: one finger scrolls the page past the map instead of getting stuck panning it. Pinch still zooms,
// circles can still be tapped, and "Move the map" turns one-finger panning on.
const isTouchScreen = () => typeof window !== 'undefined' && !!window.matchMedia?.('(pointer: coarse)').matches;

function TouchPan({ enabled }: { enabled: boolean }) {
  const map = useMap();
  useEffect(() => {
    if (enabled) map.dragging.enable();
    else map.dragging.disable();
  }, [enabled, map]);
  return null;
}

export function ComplaintMap({ filterType = 'all', scope = 'own', only }: ComplaintMapProps) {
  const { pathname } = useLocation();
  const base = pathname.startsWith('/gram-panchayat') ? '/gram-panchayat' : '/zilla-parishad';
  const [showResolved, setShowResolved] = useState(false);
  const [touch] = useState(isTouchScreen);
  const [panning, setPanning] = useState(false);

  const complaints = useComplaintRecords(scope);
  const locations = useQuery({ queryKey: ['location-options'], queryFn: fetchLocationOptions, staleTime: 10 * 60_000 });

  const places = useMemo<Place[]>(() => {
    const now = Date.now();
    const byId = new Map((locations.data || []).map((l) => [l.id, l]));
    const groups = new Map<string, Place>();
    for (const c of complaints.data || []) {
      if (filterType === 'urban' && !c.is_urban) continue;
      if (filterType === 'rural' && c.is_urban) continue;
      if (only && !only.includes(c.location)) continue;
      const loc = byId.get(c.location);
      const lat = Number(loc?.latitude), lng = Number(loc?.longitude);
      if (!loc || !Number.isFinite(lat) || !Number.isFinite(lng) || (lat === 0 && lng === 0)) continue;
      const p = groups.get(loc.id) || { id: loc.id, name: loc.name, lat, lng, taluka: loc.taluka, open: [], overdue: 0, resolved: 0, tone: 'clear' as Tone };
      if (c.status === 'resolved') p.resolved += 1;
      else {
        p.open.push(c);
        if (c.due_at && new Date(c.due_at).getTime() < now) p.overdue += 1;
      }
      groups.set(loc.id, p);
    }
    return [...groups.values()].map((p) => ({
      ...p,
      tone: p.overdue ? 'overdue' : p.open.some((c) => c.priority === 'critical' || c.priority === 'high') ? 'urgent' : p.open.length ? 'open' : 'clear',
      open: p.open.sort((a, b) => new Date(a.due_at || a.created_at).getTime() - new Date(b.due_at || b.created_at).getTime()),
    } as Place));
  }, [complaints.data, locations.data, filterType, only]);

  const visible = showResolved ? places : places.filter((p) => p.open.length);
  const totals = places.reduce((t, p) => ({ open: t.open + p.open.length, overdue: t.overdue + p.overdue }), { open: 0, overdue: 0 });
  const loading = complaints.isLoading || locations.isLoading;

  return (
    <div className="dashboard-section">
      <div className="mb-4 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h3 className="flex items-center gap-2 font-semibold"><MapPin className="h-4 w-4 text-primary" /> Complaints by place</h3>
          <p className="text-sm text-muted-foreground">
            {loading ? 'Loading…' : `${totals.open} open in ${places.filter((p) => p.open.length).length} places${totals.overdue ? ` · ${totals.overdue} past deadline` : ''}`}
          </p>
        </div>
        <label className="flex cursor-pointer items-center gap-2 text-sm text-muted-foreground">
          <input type="checkbox" className="h-4 w-4 accent-[hsl(var(--primary))]" checked={showResolved} onChange={(e) => setShowResolved(e.target.checked)} />
          Show places with no open complaints
        </label>
      </div>

      {/* z-0 keeps Leaflet's internal z-indexes below the app's drawers and dialogs */}
      <div className="relative z-0 h-[320px] overflow-hidden rounded-xl border sm:h-[420px]">
        <MapContainer bounds={PUNE} scrollWheelZoom={false} dragging={!touch} className="h-full w-full" attributionControl>
          {touch && <TouchPan enabled={panning} />}
          <Tiles />
          <FitToPlaces places={visible} />
          {visible.map((p) => {
            const tone = TONE[p.tone];
            const radius = 7 + Math.min(16, Math.sqrt(p.open.length) * 4);
            return (
              <CircleMarker key={p.id} center={[p.lat, p.lng]} radius={radius}
                pathOptions={{ color: 'white', weight: 2, fillColor: tone.color, fillOpacity: 0.85 }}>
                <Tooltip direction="top" offset={[0, -radius]}>{p.name}: {p.open.length} open</Tooltip>
                <Popup minWidth={240} maxWidth={300}>
                  <div className="space-y-2 font-sans">
                    <div>
                      <div className="text-sm font-semibold">{p.name}</div>
                      {p.taluka && <div className="text-xs text-muted-foreground">{p.taluka} taluka</div>}
                    </div>
                    <div className="flex gap-3 text-xs">
                      <span><b>{p.open.length}</b> open</span>
                      {p.overdue > 0 && <span className="text-destructive"><b>{p.overdue}</b> past deadline</span>}
                      <span className="text-muted-foreground"><b>{p.resolved}</b> resolved</span>
                    </div>
                    {p.open.length > 0 && (
                      <ul className="space-y-1 border-t pt-2">
                        {p.open.slice(0, 4).map((c) => (
                          <li key={c.id}>
                            <Link to={`${base}/complaints?open=${c.id}`} className="block truncate text-xs text-primary hover:underline">
                              {c.ticket_number} · {c.title}
                            </Link>
                          </li>
                        ))}
                        {p.open.length > 4 && <li className="text-xs text-muted-foreground">+{p.open.length - 4} more</li>}
                      </ul>
                    )}
                  </div>
                </Popup>
              </CircleMarker>
            );
          })}
        </MapContainer>
        {!loading && visible.length === 0 && (
          <div className="pointer-events-none absolute inset-0 z-[500] flex items-center justify-center">
            <div className="rounded-lg bg-card/95 px-4 py-2 text-sm text-muted-foreground shadow">No open complaints to show</div>
          </div>
        )}
        {touch && (
          <button type="button" onClick={() => setPanning((p) => !p)} aria-pressed={panning}
            className={cn('absolute bottom-3 left-1/2 z-[500] inline-flex -translate-x-1/2 items-center gap-1.5 rounded-full px-4 py-2 text-sm font-medium shadow-md',
              panning ? 'bg-primary text-primary-foreground' : 'bg-card/95 text-foreground')}>
            <Move className="h-4 w-4" /> {panning ? 'Done moving' : 'Move the map'}
          </button>
        )}
      </div>

      <div className="mt-3 flex flex-wrap gap-x-4 gap-y-1.5 text-xs text-muted-foreground">
        {(Object.keys(TONE) as Tone[]).filter((t) => showResolved || t !== 'clear').map((t) => (
          <span key={t} className="inline-flex items-center gap-1.5">
            <span className={cn('h-2.5 w-2.5 rounded-full ring-2 ring-white')} style={{ background: TONE[t].color }} /> {TONE[t].label}
          </span>
        ))}
        <span className="w-full sm:ml-auto sm:w-auto">Bigger circle = more open complaints</span>
      </div>
    </div>
  );
}
