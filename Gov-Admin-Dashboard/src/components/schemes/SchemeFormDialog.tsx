import { ReactNode, useEffect, useState } from 'react';
import { useMutation, useQuery } from '@tanstack/react-query';
import { Loader2, Sparkles } from 'lucide-react';
import { toast } from 'sonner';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Textarea } from '@/components/ui/textarea';
import { NewSchemePayload, previewCriteria, SchemeCriteria } from '@/lib/adminApi';
import { criteriaChips, SCHEME_CATEGORIES, SchemeFormValues, toPayload } from './schemeForm';

export function CriteriaChips({ criteria, empty }: { criteria?: SchemeCriteria | null; empty?: ReactNode }) {
  const chips = criteriaChips(criteria);
  if (!chips.length) return <>{empty ?? <span className="text-xs text-muted-foreground">No conditions found - everyone will be shown this scheme.</span>}</>;
  return (
    <div className="flex flex-wrap gap-1.5">
      {chips.map((c) => (
        <Badge key={c.label} variant={c.soft ? 'outline' : 'secondary'} className="font-normal" title={c.soft ? 'Checked only when the citizen has filled it in' : undefined}>
          {c.label}
        </Badge>
      ))}
    </div>
  );
}

interface Props {
  open: boolean;
  title: string;
  description: ReactNode;
  initial: SchemeFormValues;
  submitLabel: string;
  aside?: ReactNode;
  onSubmit: (payload: NewSchemePayload) => Promise<unknown>;
  onDone: () => void;
  onClose: () => void;
}

export function SchemeFormDialog({ open, title, description, initial, submitLabel, aside, onSubmit, onDone, onClose }: Props) {
  const [f, setF] = useState<SchemeFormValues>(initial);
  const set = (k: keyof SchemeFormValues, v: string) => setF((x) => ({ ...x, [k]: v }));

  // live preview of how the eligibility text will be matched against citizen profiles
  const [eligibilityDebounced, setEligibilityDebounced] = useState(initial.eligibility);
  useEffect(() => {
    const t = setTimeout(() => setEligibilityDebounced(f.eligibility), 500);
    return () => clearTimeout(t);
  }, [f.eligibility]);
  const preview = useQuery({
    queryKey: ['criteria-preview', eligibilityDebounced, f.name],
    queryFn: () => previewCriteria(eligibilityDebounced, f.name),
    enabled: open && eligibilityDebounced.trim().length > 5,
    staleTime: 60_000,
  });

  const m = useMutation({
    mutationFn: () => onSubmit(toPayload(f)),
    onSuccess: onDone,
    onError: (e: Error) => toast.error(e.message),
  });
  const ok = f.name.trim() && f.eligibility.trim() && f.benefits.trim() && !m.isPending;

  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
          <DialogDescription>{description}</DialogDescription>
        </DialogHeader>
        {aside}
        <div className="grid grid-cols-1 gap-4 py-2 sm:grid-cols-2">
          <div className="sm:col-span-2"><Label>Scheme name <span className="text-destructive">*</span></Label>
            <Input className="mt-1.5" value={f.name} onChange={(e) => set('name', e.target.value)} /></div>
          <div>
            <Label>Category</Label>
            <Select value={f.department} onValueChange={(v) => set('department', v)}>
              <SelectTrigger className="mt-1.5"><SelectValue /></SelectTrigger>
              <SelectContent>{SCHEME_CATEGORIES.map((c) => <SelectItem key={c} value={c}>{c}</SelectItem>)}</SelectContent>
            </Select>
          </div>
          <div>
            <Label>Applies to</Label>
            <Select value={f.state || 'central'} onValueChange={(v) => set('state', v)}>
              <SelectTrigger className="mt-1.5"><SelectValue /></SelectTrigger>
              <SelectContent>
                <SelectItem value="central">All India (central)</SelectItem>
                <SelectItem value="Maharashtra">Maharashtra only</SelectItem>
              </SelectContent>
            </Select>
          </div>
          <div className="sm:col-span-2"><Label>Run by (ministry / department)</Label>
            <Input className="mt-1.5" value={f.ministry} onChange={(e) => set('ministry', e.target.value)} /></div>
          <div className="sm:col-span-2">
            <Label>Who can apply <span className="text-destructive">*</span></Label>
            <Textarea className="mt-1.5" rows={3} value={f.eligibility} onChange={(e) => set('eligibility', e.target.value)}
              placeholder="e.g. Women aged 21 to 60 years with annual family income below Rs 2.5 lakh" />
            <div className="mt-2 rounded-lg bg-muted/50 p-3">
              <div className="mb-1.5 flex items-center gap-1.5 text-xs font-medium text-muted-foreground">
                <Sparkles className="h-3.5 w-3.5 text-accent" /> Citizens will be matched on
                {preview.isFetching && <Loader2 className="h-3 w-3 animate-spin" />}
              </div>
              {f.eligibility.trim().length > 5
                ? <CriteriaChips criteria={preview.data} />
                : <span className="text-xs text-muted-foreground">Write who can apply to see how alerts will be targeted.</span>}
            </div>
          </div>
          <div className="sm:col-span-2"><Label>Benefits <span className="text-destructive">*</span></Label>
            <Textarea className="mt-1.5" rows={2} value={f.benefits} onChange={(e) => set('benefits', e.target.value)} /></div>
          <div className="sm:col-span-2"><Label>How to apply</Label>
            <Textarea className="mt-1.5" rows={2} value={f.application_process} onChange={(e) => set('application_process', e.target.value)} /></div>
          <div><Label>Last date (optional)</Label>
            <Input className="mt-1.5" type="date" value={f.deadline} onChange={(e) => set('deadline', e.target.value)} /></div>
          <div><Label>Official link</Label>
            <Input className="mt-1.5" type="url" inputMode="url" autoCapitalize="none" value={f.source_url} placeholder="https://" onChange={(e) => set('source_url', e.target.value)} /></div>
          <div className="sm:col-span-2"><Label>Documents needed (one per line)</Label>
            <Textarea className="mt-1.5" rows={3} value={f.docs} placeholder={'Aadhaar card\nIncome certificate\nBank passbook'} onChange={(e) => set('docs', e.target.value)} /></div>
          <div className="sm:col-span-2"><Label>Description</Label>
            <Textarea className="mt-1.5" rows={3} value={f.description} onChange={(e) => set('description', e.target.value)} /></div>
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={onClose}>Cancel</Button>
          <Button disabled={!ok} onClick={() => m.mutate()}>
            {m.isPending && <Loader2 className="mr-2 h-4 w-4 animate-spin" />} {submitLabel}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
