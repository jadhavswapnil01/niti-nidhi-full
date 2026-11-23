import { useEffect, useMemo, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { AnimatePresence, motion } from 'framer-motion';
import {
  Ban, Blocks, CheckCircle2, Clock, Copy, ExternalLink, FileCheck, FileDown, Hourglass, Loader2, Plus, ScanLine, Search, ShieldCheck,
  UserRound, XCircle,
} from 'lucide-react';
import { toast } from 'sonner';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Textarea } from '@/components/ui/textarea';
import {
  Certificate, CitizenOption, fetchCertificates, issueCertificate, revokeCertificate, searchCitizens,
} from '@/lib/adminApi';
import { cn } from '@/lib/utils';

interface DocumentsPageProps {
  type: 'gram_panchayat' | 'zilla_parishad';
}

type Field = { key: string; label: string; type?: 'date' | 'number'; placeholder?: string };

// What each certificate states. These go into the signed PDF and the tamper-proof hash.
const DOC_TYPES: { id: string; label: string; validYears?: number; fields: Field[] }[] = [
  { id: 'income_certificate', label: 'Income Certificate', validYears: 1, fields: [
    { key: 'annual_family_income', label: 'Annual family income (Rs)', type: 'number' },
    { key: 'financial_year', label: 'Financial year', placeholder: '2025-26' },
    { key: 'source_of_income', label: 'Main source of income', placeholder: 'Agriculture' },
  ] },
  { id: 'caste_certificate', label: 'Caste Certificate', fields: [
    { key: 'caste', label: 'Caste' },
    { key: 'category', label: 'Category', placeholder: 'SC / ST / OBC / VJNT / SBC' },
  ] },
  { id: 'domicile_certificate', label: 'Domicile Certificate', fields: [
    { key: 'residing_since', label: 'Residing in Maharashtra since (year)', type: 'number' },
    { key: 'address', label: 'Address' },
  ] },
  { id: 'birth_certificate', label: 'Birth Certificate', fields: [
    { key: 'date_of_birth', label: 'Date of birth', type: 'date' },
    { key: 'place_of_birth', label: 'Place of birth' },
    { key: 'father_name', label: "Father's name" },
    { key: 'mother_name', label: "Mother's name" },
  ] },
  { id: 'death_certificate', label: 'Death Certificate', fields: [
    { key: 'deceased_name', label: 'Name of deceased' },
    { key: 'date_of_death', label: 'Date of death', type: 'date' },
    { key: 'place_of_death', label: 'Place of death' },
  ] },
  { id: 'land_record', label: 'Land Record (7/12)', fields: [
    { key: 'survey_number', label: 'Survey / Gat number' },
    { key: 'area_hectares', label: 'Area (hectares)', type: 'number' },
    { key: 'village', label: 'Village' },
  ] },
  { id: 'ration_card', label: 'Ration Card', fields: [
    { key: 'card_type', label: 'Card type', placeholder: 'AAY / PHH / NPH' },
    { key: 'family_members', label: 'Family members', type: 'number' },
  ] },
  { id: 'property_tax_receipt', label: 'Property Tax Receipt', validYears: 1, fields: [
    { key: 'property_number', label: 'Property number' },
    { key: 'amount_paid', label: 'Amount paid (Rs)', type: 'number' },
    { key: 'tax_year', label: 'Tax year', placeholder: '2025-26' },
  ] },
];
const typeLabel = (id: string) => DOC_TYPES.find((t) => t.id === id)?.label ?? id;

const fmtDate = (iso?: string | null) =>
  iso ? new Date(iso).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' }) : '—';

const statusOf = (c: Certificate) => (c.status === 'revoked' ? 'revoked' : c.is_expired || c.status === 'expired' ? 'expired' : 'active');
const STATUS_UI = {
  active: { label: 'Valid', icon: CheckCircle2, cls: 'bg-success/10 text-success' },
  expired: { label: 'Expired', icon: Clock, cls: 'bg-warning/10 text-warning' },
  revoked: { label: 'Revoked', icon: XCircle, cls: 'bg-destructive/10 text-destructive' },
};

const copy = async (text: string, what: string) => {
  try { await navigator.clipboard.writeText(text); toast.success(`${what} copied`); } catch { toast.error('Could not copy'); }
};

const plusYears = (years: number) => {
  const d = new Date();
  d.setFullYear(d.getFullYear() + years);
  return d.toISOString().slice(0, 10);
};

// ---------------------------------------------------------------- issue dialog
function IssueDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const qc = useQueryClient();
  const [query, setQuery] = useState('');
  const [debounced, setDebounced] = useState('');
  const [citizen, setCitizen] = useState<CitizenOption | null>(null);
  const [docType, setDocType] = useState('income_certificate');
  const [holder, setHolder] = useState('');
  const [aadhaar, setAadhaar] = useState('');
  const [expires, setExpires] = useState(plusYears(1));
  const [details, setDetails] = useState<Record<string, string>>({});
  const [issued, setIssued] = useState<Certificate | null>(null);

  useEffect(() => {
    const t = setTimeout(() => setDebounced(query.trim()), 300);
    return () => clearTimeout(t);
  }, [query]);

  const results = useQuery({
    queryKey: ['citizen-search', debounced],
    queryFn: () => searchCitizens(debounced),
    enabled: debounced.length >= 2 && !citizen,
  });

  const spec = DOC_TYPES.find((t) => t.id === docType)!;
  const digits = aadhaar.replace(/\D/g, '');

  const pickType = (id: string) => {
    setDocType(id);
    setDetails({});
    const years = DOC_TYPES.find((t) => t.id === id)?.validYears;
    setExpires(years ? plusYears(years) : '');
  };
  const pickCitizen = (c: CitizenOption) => {
    setCitizen(c);
    setHolder([c.first_name, c.last_name].filter(Boolean).join(' ') || c.username);
  };

  const m = useMutation({
    mutationFn: () => issueCertificate({
      document_type: docType,
      citizen_phone: citizen!.phone_number,
      citizen_aadhaar: digits,
      citizen_name: holder.trim(),
      expires_at: expires || undefined,
      details: Object.fromEntries(Object.entries(details).filter(([, v]) => v.trim())),
    }),
    onSuccess: (doc) => {
      setIssued(doc);
      qc.invalidateQueries({ queryKey: ['certificates'] });
      toast.success('Certificate issued. The citizen has been notified in the app.');
    },
    onError: (e: Error) => toast.error(e.message),
  });

  const ready = citizen && holder.trim() && digits.length === 12 && !m.isPending;

  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="sm:max-w-xl">
        {issued ? (
          <motion.div initial={{ opacity: 0, scale: 0.97 }} animate={{ opacity: 1, scale: 1 }} className="space-y-5 py-2 text-center">
            <motion.div initial={{ scale: 0 }} animate={{ scale: 1, transition: { type: 'spring', stiffness: 300, damping: 18, delay: 0.05 } }}
              className="mx-auto flex h-14 w-14 items-center justify-center rounded-full bg-success/10">
              <ShieldCheck className="h-7 w-7 text-success" />
            </motion.div>
            <div>
              <h3 className="text-lg font-semibold">{typeLabel(issued.document_type)} issued</h3>
              <p className="text-sm text-muted-foreground">for {issued.citizen_name} · Aadhaar {issued.citizen_aadhaar}</p>
            </div>
            <code className="block truncate rounded-md bg-muted px-3 py-2 font-mono text-xs">{issued.blockchain_hash}</code>
            <div className="flex flex-wrap justify-center gap-2">
              {issued.document_file && (
                <Button asChild><a href={issued.document_file} target="_blank" rel="noreferrer"><FileDown className="mr-2 h-4 w-4" /> Open PDF</a></Button>
              )}
              {issued.verify_url && (
                <Button variant="outline" onClick={() => copy(issued.verify_url!, 'Verify link')}><Copy className="mr-2 h-4 w-4" /> Copy verify link</Button>
              )}
            </div>
            <Button variant="ghost" onClick={onClose}>Done</Button>
          </motion.div>
        ) : (
          <>
            <DialogHeader>
              <DialogTitle>Issue a certificate</DialogTitle>
              <DialogDescription>
                The PDF is signed by the server and carries a QR code. Anyone can scan it to check the certificate is genuine.
              </DialogDescription>
            </DialogHeader>

            <div className="space-y-5 py-1">
              {/* 1. citizen */}
              <section className="space-y-2">
                <Label>Citizen (must have the app account)</Label>
                {citizen ? (
                  <div className="flex items-center gap-3 rounded-lg border bg-muted/40 p-3">
                    <div className="flex h-9 w-9 items-center justify-center rounded-full bg-primary/10 text-primary"><UserRound className="h-4 w-4" /></div>
                    <div className="min-w-0 flex-1">
                      <div className="truncate text-sm font-medium">{[citizen.first_name, citizen.last_name].filter(Boolean).join(' ') || citizen.username}</div>
                      <div className="truncate text-xs text-muted-foreground">{citizen.phone_number}{citizen.panchayat_name ? ` · ${citizen.panchayat_name}` : ''}</div>
                    </div>
                    <Button size="sm" variant="ghost" onClick={() => { setCitizen(null); setQuery(''); }}>Change</Button>
                  </div>
                ) : (
                  <div>
                    <div className="relative">
                      <Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
                      <Input autoFocus className="pl-9" placeholder="Search by name or mobile number" value={query} onChange={(e) => setQuery(e.target.value)} />
                    </div>
                    {debounced.length >= 2 && (
                      <div className="mt-1 overflow-hidden rounded-lg border bg-popover shadow-sm">
                        {results.isLoading ? (
                          <div className="flex items-center gap-2 p-3 text-sm text-muted-foreground"><Loader2 className="h-4 w-4 animate-spin" /> Searching…</div>
                        ) : results.data?.length ? results.data.map((c) => (
                          <button key={c.id} type="button" onClick={() => pickCitizen(c)}
                            className="flex w-full items-center justify-between gap-3 px-3 py-2 text-left text-sm transition-colors hover:bg-muted">
                            <span className="truncate">{[c.first_name, c.last_name].filter(Boolean).join(' ') || c.username}</span>
                            <span className="shrink-0 text-xs text-muted-foreground">{c.phone_number}</span>
                          </button>
                        )) : (
                          <div className="p-3 text-sm text-muted-foreground">No citizen found. They need to sign up in the app first.</div>
                        )}
                      </div>
                    )}
                  </div>
                )}
              </section>

              {/* 2. certificate */}
              <section className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                <div className="sm:col-span-2">
                  <Label>Certificate</Label>
                  <Select value={docType} onValueChange={pickType}>
                    <SelectTrigger className="mt-1.5"><SelectValue /></SelectTrigger>
                    <SelectContent>{DOC_TYPES.map((t) => <SelectItem key={t.id} value={t.id}>{t.label}</SelectItem>)}</SelectContent>
                  </Select>
                </div>
                <div>
                  <Label>Name on certificate</Label>
                  <Input className="mt-1.5" value={holder} onChange={(e) => setHolder(e.target.value)} />
                </div>
                <div>
                  <Label>Aadhaar number</Label>
                  <Input className="mt-1.5 font-mono tracking-wider" inputMode="numeric" placeholder="1234 5678 9012"
                    value={digits.replace(/(\d{4})(?=\d)/g, '$1 ')} maxLength={14} onChange={(e) => setAadhaar(e.target.value)} />
                  <p className={cn('mt-1 text-xs', digits && digits.length !== 12 ? 'text-destructive' : 'text-muted-foreground')}>
                    {digits && digits.length !== 12 ? `${digits.length}/12 digits` : 'Stored masked; only the last 4 digits are shown.'}
                  </p>
                </div>
                {spec.fields.map((f) => (
                  <div key={f.key}>
                    <Label>{f.label}</Label>
                    <Input className="mt-1.5" type={f.type || 'text'} placeholder={f.placeholder} value={details[f.key] || ''}
                      onChange={(e) => setDetails({ ...details, [f.key]: e.target.value })} />
                  </div>
                ))}
                <div>
                  <Label>Valid until (optional)</Label>
                  <Input className="mt-1.5" type="date" value={expires} onChange={(e) => setExpires(e.target.value)} />
                </div>
              </section>
            </div>

            <DialogFooter>
              <Button variant="outline" onClick={onClose}>Cancel</Button>
              <Button disabled={!ready} onClick={() => m.mutate()}>
                {m.isPending ? <Loader2 className="mr-2 h-4 w-4 animate-spin" /> : <FileCheck className="mr-2 h-4 w-4" />} Issue certificate
              </Button>
            </DialogFooter>
          </>
        )}
      </DialogContent>
    </Dialog>
  );
}

// ---------------------------------------------------------------- revoke dialog
function RevokeDialog({ doc, onClose }: { doc: Certificate | null; onClose: () => void }) {
  const qc = useQueryClient();
  const [reason, setReason] = useState('');
  const m = useMutation({
    mutationFn: () => revokeCertificate(doc!.id, reason),
    onSuccess: () => { toast.success('Certificate revoked. Scanning its QR now shows it as not valid.'); qc.invalidateQueries({ queryKey: ['certificates'] }); onClose(); },
    onError: (e: Error) => toast.error(e.message),
  });
  return (
    <Dialog open={!!doc} onOpenChange={(o) => !o && onClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Revoke this certificate?</DialogTitle>
          <DialogDescription>
            {doc && `${typeLabel(doc.document_type)} of ${doc.citizen_name}.`} This cannot be undone. Anyone who scans it will be told it is no longer valid, and the revocation is also recorded on the blockchain.
          </DialogDescription>
        </DialogHeader>
        <div>
          <Label>Reason</Label>
          <Textarea className="mt-1.5" rows={3} value={reason} placeholder="e.g. Issued with wrong income figure; re-issued."
            onChange={(e) => setReason(e.target.value)} />
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={onClose}>Keep it</Button>
          <Button variant="destructive" disabled={!reason.trim() || m.isPending} onClick={() => m.mutate()}>
            {m.isPending && <Loader2 className="mr-2 h-4 w-4 animate-spin" />} Revoke
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

// ---------------------------------------------------------------- page
export function DocumentsPage(_props: DocumentsPageProps) {
  const [search, setSearch] = useState('');
  const [typeFilter, setTypeFilter] = useState('all');
  const [statusFilter, setStatusFilter] = useState<'all' | 'active' | 'expired' | 'revoked'>('all');
  const [issuing, setIssuing] = useState(false);
  const [revoking, setRevoking] = useState<Certificate | null>(null);

  const { data, isLoading, isError, refetch } = useQuery({ queryKey: ['certificates'], queryFn: fetchCertificates });
  const docs = useMemo(() => data?.results || [], [data]);

  const counts = useMemo(() => ({
    total: docs.length,
    active: docs.filter((d) => statusOf(d) === 'active').length,
    inactive: docs.filter((d) => statusOf(d) !== 'active').length,
    scans: docs.reduce((n, d) => n + (d.verification_count || 0), 0),
  }), [docs]);

  const shown = docs.filter((d) => {
    const q = search.trim().toLowerCase();
    return (!q || d.citizen_name.toLowerCase().includes(q) || d.blockchain_hash.toLowerCase().includes(q))
      && (typeFilter === 'all' || d.document_type === typeFilter)
      && (statusFilter === 'all' || statusOf(d) === statusFilter);
  });

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h2 className="text-2xl font-bold">Certificates</h2>
          <p className="text-muted-foreground">Digitally signed certificates with a QR code anyone can scan to check them.</p>
        </div>
        <Button className="bg-accent text-accent-foreground hover:bg-accent/90" onClick={() => setIssuing(true)}>
          <Plus className="mr-2 h-4 w-4" /> Issue certificate
        </Button>
      </div>

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        {[
          { label: 'Issued', value: counts.total, icon: FileCheck, tone: 'bg-primary/10 text-primary' },
          { label: 'Valid now', value: counts.active, icon: ShieldCheck, tone: 'bg-success/10 text-success' },
          { label: 'Expired or revoked', value: counts.inactive, icon: Ban, tone: 'bg-warning/10 text-warning' },
          { label: 'QR scans', value: counts.scans, icon: ScanLine, tone: 'bg-accent/10 text-accent' },
        ].map((s, i) => (
          <motion.div key={s.label} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0, transition: { delay: i * 0.05 } }}
            className="flex items-center gap-2.5 rounded-xl border bg-card p-3 shadow-sm sm:gap-3 sm:p-4">
            <div className={cn('flex h-9 w-9 shrink-0 items-center justify-center rounded-lg sm:h-10 sm:w-10', s.tone)}><s.icon className="h-4 w-4 sm:h-5 sm:w-5" /></div>
            <div className="min-w-0">
              <div className="text-xl font-semibold leading-none">{isLoading ? '–' : s.value}</div>
              <div className="mt-1 text-xs text-muted-foreground">{s.label}</div>
            </div>
          </motion.div>
        ))}
      </div>

      <Card>
        <CardContent className="flex flex-col gap-3 p-4 md:flex-row md:items-center">
          <div className="relative flex-1">
            <Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
            <Input className="pl-9" placeholder="Search by name or certificate hash" value={search} onChange={(e) => setSearch(e.target.value)} />
          </div>
          <Select value={typeFilter} onValueChange={setTypeFilter}>
            <SelectTrigger className="md:w-[210px]"><SelectValue /></SelectTrigger>
            <SelectContent>
              <SelectItem value="all">All certificates</SelectItem>
              {DOC_TYPES.map((t) => <SelectItem key={t.id} value={t.id}>{t.label}</SelectItem>)}
            </SelectContent>
          </Select>
          <div className="flex gap-1 rounded-lg bg-muted p-1">
            {(['all', 'active', 'expired', 'revoked'] as const).map((s) => (
              <button key={s} type="button" onClick={() => setStatusFilter(s)}
                className={cn('relative flex-1 rounded-md px-3 py-2 text-xs font-medium transition-colors md:flex-none md:py-1.5',
                  statusFilter === s ? 'text-foreground' : 'text-muted-foreground hover:text-foreground')}>
                {statusFilter === s && <motion.span layoutId="cert-status" className="absolute inset-0 rounded-md bg-card shadow-sm" />}
                <span className="relative">{s === 'all' ? 'All' : STATUS_UI[s].label}</span>
              </button>
            ))}
          </div>
        </CardContent>
      </Card>

      {isLoading ? (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3">{[0, 1, 2].map((i) => <div key={i} className="h-56 animate-pulse rounded-xl bg-muted" />)}</div>
      ) : isError ? (
        <Card><CardContent className="py-12 text-center">
          <p className="text-sm text-destructive">Could not load certificates.</p>
          <Button variant="outline" size="sm" className="mt-3" onClick={() => refetch()}>Try again</Button>
        </CardContent></Card>
      ) : shown.length === 0 ? (
        <Card><CardContent className="py-14 text-center text-muted-foreground">
          <FileCheck className="mx-auto mb-3 h-10 w-10 opacity-30" />
          {docs.length ? 'No certificates match these filters.' : 'No certificates issued yet.'}
        </CardContent></Card>
      ) : (
        <motion.div layout className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3">
          <AnimatePresence initial={false}>
            {shown.map((doc, i) => {
              const st = STATUS_UI[statusOf(doc)];
              return (
                <motion.div key={doc.id} layout initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0, transition: { delay: Math.min(i * 0.03, 0.3) } }}
                  exit={{ opacity: 0, scale: 0.97 }}>
                  <Card className="flex h-full flex-col transition-shadow hover:shadow-md">
                    <CardContent className="flex flex-1 flex-col gap-4 p-5">
                      <div className="flex items-start justify-between gap-3">
                        <div className="min-w-0">
                          <h4 className="truncate font-semibold">{doc.document_type_label || typeLabel(doc.document_type)}</h4>
                          <p className="truncate text-sm text-muted-foreground">{doc.citizen_name}</p>
                        </div>
                        <span className={cn('inline-flex shrink-0 items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium', st.cls)}>
                          <st.icon className="h-3 w-3" /> {st.label}
                        </span>
                      </div>

                      <dl className="grid grid-cols-2 gap-x-4 gap-y-2 text-xs">
                        <div><dt className="text-muted-foreground">Aadhaar</dt><dd className="font-mono">{doc.citizen_aadhaar}</dd></div>
                        <div><dt className="text-muted-foreground">Scanned</dt><dd>{doc.verification_count} time{doc.verification_count === 1 ? '' : 's'}</dd></div>
                        <div><dt className="text-muted-foreground">Issued</dt><dd>{fmtDate(doc.issued_at)}</dd></div>
                        <div><dt className="text-muted-foreground">Valid until</dt><dd>{doc.expires_at ? fmtDate(doc.expires_at) : 'No expiry'}</dd></div>
                        <div className="col-span-2"><dt className="text-muted-foreground">Issued by</dt>
                          <dd className="truncate">{[doc.issued_by_name, doc.issuing_authority_name].filter(Boolean).join(' · ') || '—'}</dd></div>
                        <div className="col-span-2"><dt className="text-muted-foreground">Blockchain</dt>
                          <dd>{doc.blockchain?.recorded ? (
                            <span className="inline-flex items-center gap-1 text-success" title={doc.blockchain.tx ?? ''}>
                              <Blocks className="h-3 w-3" /> Recorded · block {doc.blockchain.block}
                              {doc.status === 'revoked' && (doc.blockchain.revoked_on_chain ? ' · revocation recorded' : ' · revocation pending')}
                            </span>
                          ) : (
                            <span className="inline-flex items-center gap-1 text-muted-foreground"><Hourglass className="h-3 w-3" /> Waiting for the next batch (every 2 min)</span>
                          )}</dd></div>
                      </dl>

                      <button type="button" onClick={() => copy(doc.blockchain_hash, 'Certificate hash')} title="Copy hash"
                        className="flex items-center gap-2 rounded-md bg-muted px-2.5 py-1.5 text-left transition-colors hover:bg-muted/70">
                        <code className="flex-1 truncate font-mono text-[11px] text-muted-foreground">{doc.blockchain_hash}</code>
                        <Copy className="h-3 w-3 shrink-0 text-muted-foreground" />
                      </button>

                      <div className="mt-auto flex gap-2 border-t pt-3">
                        {doc.document_file ? (
                          <Button asChild variant="outline" size="sm" className="flex-1">
                            <a href={doc.document_file} target="_blank" rel="noreferrer"><FileDown className="mr-1.5 h-3.5 w-3.5" /> PDF</a>
                          </Button>
                        ) : <Button variant="outline" size="sm" className="flex-1" disabled>No PDF</Button>}
                        {doc.verify_url && (
                          <Button asChild variant="outline" size="sm" className="flex-1">
                            <a href={doc.verify_url} target="_blank" rel="noreferrer"><ExternalLink className="mr-1.5 h-3.5 w-3.5" /> Verify</a>
                          </Button>
                        )}
                        {doc.status === 'active' && (
                          <Button variant="ghost" size="sm" className="text-destructive hover:bg-destructive/10 hover:text-destructive" onClick={() => setRevoking(doc)}>
                            Revoke
                          </Button>
                        )}
                      </div>
                    </CardContent>
                  </Card>
                </motion.div>
              );
            })}
          </AnimatePresence>
        </motion.div>
      )}

      {issuing && <IssueDialog open onClose={() => setIssuing(false)} />}
      {revoking && <RevokeDialog key={revoking.id} doc={revoking} onClose={() => setRevoking(null)} />}
    </div>
  );
}
