// Shared scheme-form helpers (kept apart from the components so React fast refresh keeps working).
import { NewSchemePayload, SchemeCriteria } from '@/lib/adminApi';

export const SCHEME_CATEGORIES = ['Agriculture', 'Health', 'Business', 'Education', 'Women', 'Housing', 'Science', 'Sports', 'Public Safety', 'General'];

const CATEGORY_LABEL: Record<string, string> = { sc: 'SC', st: 'ST', obc: 'OBC', ews: 'EWS', minority: 'Minority', general: 'General' };
const rupees = (n: number) => (n >= 100000 ? `₹${(n / 100000).toLocaleString('en-IN', { maximumFractionDigits: 2 })} lakh` : `₹${n.toLocaleString('en-IN')}`);

// Plain-language list of what the matcher reads from eligibility text.
export function criteriaChips(c?: SchemeCriteria | null): { label: string; soft: boolean }[] {
  if (!c) return [];
  const soft = new Set(c.soft || []);
  const out: { label: string; soft: boolean }[] = [];
  if (c.gender) out.push({ label: c.gender === 'female' ? 'Women only' : 'Men only', soft: soft.has('gender') });
  if (c.min_age != null || c.max_age != null) {
    const label = c.min_age != null && c.max_age != null ? `Age ${c.min_age}–${c.max_age}` : c.min_age != null ? `Age ${c.min_age}+` : `Age up to ${c.max_age}`;
    out.push({ label, soft: soft.has('min_age') || soft.has('max_age') });
  }
  if (c.max_income) out.push({ label: `Income under ${rupees(c.max_income)}`, soft: soft.has('max_income') });
  if (c.categories?.length) out.push({ label: c.categories.map((x) => CATEGORY_LABEL[x] || x).join(' / '), soft: soft.has('categories') });
  c.occupations?.forEach((o) => out.push({ label: o.charAt(0).toUpperCase() + o.slice(1).replace('_', ' '), soft: soft.has('occupations') }));
  if (c.disability) out.push({ label: 'Persons with disability', soft: soft.has('disability') });
  if (c.bpl) out.push({ label: 'BPL families', soft: soft.has('bpl') });
  if (c.residence) out.push({ label: c.residence === 'rural' ? 'Rural residents' : 'Urban residents', soft: soft.has('residence') });
  return out;
}

export type SchemeFormValues = {
  name: string; description: string; eligibility: string; benefits: string; department: string; ministry: string;
  state: string; application_process: string; deadline: string; source_url: string; docs: string;
};

export const emptyScheme: SchemeFormValues = {
  name: '', description: '', eligibility: '', benefits: '', department: 'General', ministry: '', state: '',
  application_process: '', deadline: '', source_url: '', docs: '',
};

export const toPayload = (f: SchemeFormValues): NewSchemePayload => ({
  name: f.name.trim(),
  description: f.description.trim() || f.name.trim(),
  eligibility: f.eligibility.trim(),
  benefits: f.benefits.trim(),
  department: f.department,
  ministry: f.ministry.trim(),
  state: f.state === 'central' ? '' : f.state,
  application_process: f.application_process.trim(),
  application_deadline: f.deadline ? `${f.deadline}T23:59:00` : null,
  source_url: f.source_url.trim(),
  document_names: f.docs.split(/\n|,/).map((d) => d.trim()).filter(Boolean),
});
