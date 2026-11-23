// API calls for the newer admin features: scheduler, Scheme Watch (feeds + leads), certificates,
// campaign recipients and scheme review. Shapes mirror the Django serializers (snake_case kept on purpose).
import { apiFetch } from "./api";

type Paginated<T> = { count: number; next: string | null; previous: string | null; results: T[] };

// ---------------------------------------------------------------- scheduler
export interface SchedulerSettings {
  scheme_sync_enabled: boolean;
  scheme_sync_interval_minutes: number;
  notify_new_schemes: boolean;
  sla_interval_minutes: number;
  reminders_enabled: boolean;
  quiet_hours_start: number;
  quiet_hours_end: number;
  updated_at: string;
  updated_by_name: string | null;
}

export interface JobStats {
  created?: number;
  leads?: number;
  escalated?: number;
  reminders_sent?: number;
  schemes_closed?: number;
  retrained?: boolean;
  vectors_added?: number;
  confirmed_complaints?: number;
  checked?: number;
  delivered?: number;
  errors?: Record<string, number>;
  hint?: string;
  announce?: { citizens_alerted?: number };
  [key: string]: unknown;
}

export interface JobRun {
  id: string;
  job: "scheme_sync" | "sla" | "reminders" | "learning" | "push_check" | "translate";
  job_label: string;
  trigger: "schedule" | "manual";
  status: "running" | "ok" | "error" | "skipped";
  stats: JobStats;
  message: string;
  started_at: string;
  finished_at: string | null;
}

export interface SchemeFeed {
  id: string;
  name: string;
  kind: "hf_dataset" | "json" | "rss";
  source_type: "official" | "news" | "dataset";
  url: string;
  keywords: string[];
  enabled: boolean;
  trusted: boolean;
  last_synced_at: string | null;
  last_status: string;
  created_at: string;
}

export interface SchedulerOverview {
  settings: SchedulerSettings;
  next_runs: Record<string, string>;
  recent_runs: JobRun[];
  feeds: SchemeFeed[];
  pending_announcements: number;
  unverified_schemes: number;
  leads_waiting: number;
}

export const fetchScheduler = () => apiFetch<SchedulerOverview>("/admin/scheduler/");
export const updateScheduler = (patch: Partial<SchedulerSettings>) =>
  apiFetch<SchedulerOverview>("/admin/scheduler/", { method: "PATCH", body: JSON.stringify(patch) });
export const runJobNow = (job: JobRun["job"]) =>
  apiFetch<{ started: string }>("/admin/scheduler/run/", { method: "POST", body: JSON.stringify({ job }) });

export const createFeed = (feed: Partial<SchemeFeed> & { headers?: Record<string, string> }) =>
  apiFetch<SchemeFeed>("/scheme-feeds/", { method: "POST", body: JSON.stringify(feed) });
export const updateFeed = (id: string, patch: Partial<SchemeFeed>) =>
  apiFetch<SchemeFeed>(`/scheme-feeds/${id}/`, { method: "PATCH", body: JSON.stringify(patch) });
export const deleteFeed = (id: string) => apiFetch<void>(`/scheme-feeds/${id}/`, { method: "DELETE" });

// ---------------------------------------------------------------- Scheme Watch leads
export interface SchemeLead {
  id: string;
  feed: string;
  feed_name: string;
  source_type: SchemeFeed["source_type"];
  title: string;
  summary: string;
  link: string;
  published_at: string | null;
  matched_keywords: string[];
  score: number;
  status: "new" | "converted" | "dismissed";
  scheme: string | null;
  scheme_name: string | null;
  reviewed_by_name: string | null;
  reviewed_at: string | null;
  created_at: string;
}

export const fetchLeads = (status: SchemeLead["status"] | "all" = "new") =>
  apiFetch<Paginated<SchemeLead>>(`/scheme-leads/?page_size=200${status === "all" ? "" : `&status=${status}`}`);
export const dismissLead = (id: string) => apiFetch<SchemeLead>(`/scheme-leads/${id}/dismiss/`, { method: "POST" });

export interface NewSchemePayload {
  name: string;
  description: string;
  eligibility: string;
  benefits: string;
  department: string;
  ministry?: string;
  state?: string;
  application_process?: string;
  application_deadline?: string | null;
  source_url?: string;
  document_names?: string[];
}
export const convertLead = (id: string, payload: NewSchemePayload) =>
  apiFetch<{ lead: SchemeLead; scheme: { id: string; name: string } }>(`/scheme-leads/${id}/convert/`, {
    method: "POST",
    body: JSON.stringify(payload),
  });

// ---------------------------------------------------------------- schemes (review / manual add)
export interface AdminScheme {
  id: string;
  name: string;
  description: string;
  eligibility: string;
  benefits: string;
  department: string;
  ministry: string;
  state: string;
  scheme_type: string;
  status: string;
  source: "manual" | "myscheme_community" | "feed";
  source_url: string;
  verified: boolean;
  application_deadline: string | null;
  required_documents: { document_name: string }[];
  exclusions?: string;
  application_process?: string;
  tags?: string[];
  criteria?: SchemeCriteria;
  is_new?: boolean;
  created_at: string;
  updated_at?: string;
}

export interface SchemeCriteria {
  gender?: "female" | "male";
  min_age?: number;
  max_age?: number;
  max_income?: number;
  categories?: string[];
  occupations?: string[];
  disability?: boolean;
  bpl?: boolean;
  residence?: "rural" | "urban";
  soft?: string[];
}

export const searchSchemes = (params: Record<string, string | number | boolean | undefined>) => {
  const qs = Object.entries(params)
    .filter(([, v]) => v !== undefined && v !== "")
    .map(([k, v]) => `${k}=${encodeURIComponent(String(v))}`)
    .join("&");
  return apiFetch<Paginated<AdminScheme>>(`/schemes/?${qs}`);
};
export const countSchemes = (params: Record<string, string | boolean | undefined>) =>
  searchSchemes({ ...params, page_size: 1 }).then((d) => d.count);
export const createScheme = (payload: NewSchemePayload) =>
  apiFetch<AdminScheme>("/schemes/", { method: "POST", body: JSON.stringify(payload) });
export const updateScheme = (id: string, patch: Partial<NewSchemePayload> & { status?: string }) =>
  apiFetch<AdminScheme>(`/schemes/${id}/`, { method: "PATCH", body: JSON.stringify(patch) });
export const previewCriteria = (eligibility: string, name = "") =>
  apiFetch<SchemeCriteria>("/schemes/preview-criteria/", { method: "POST", body: JSON.stringify({ eligibility, name }) });
export const setSchemeVerified = (id: string, verified: boolean) =>
  apiFetch<AdminScheme>(`/schemes/${id}/verify/`, { method: "POST", body: JSON.stringify({ verified }) });

// ---------------------------------------------------------------- certificates
export interface Certificate {
  id: string;
  document_type: string;
  document_type_label: string;
  citizen_name: string;
  citizen_aadhaar: string;
  blockchain_hash: string;
  issued_at: string;
  expires_at: string | null;
  status: "active" | "expired" | "revoked";
  issued_by_name: string | null;
  issuing_authority_name: string;
  verification_count: number;
  document_file: string | null;
  verify_url: string | null;
  is_valid: boolean;
  is_expired: boolean;
  // its fingerprint on the blockchain (backend core/chain.py); recorded within minutes of issue
  blockchain?: {
    recorded: boolean; chain_id: number | null; root: string | null; block: number | null; tx: string | null;
    recorded_at: string | null; revoked_on_chain: boolean;
  };
}

export const fetchCertificates = () =>
  apiFetch<{ count: number; results: Certificate[] }>("/documents/");

export interface IssuePayload {
  document_type: string;
  citizen_phone: string;
  citizen_aadhaar: string;
  citizen_name?: string;
  expires_at?: string;
  details?: Record<string, string>;
}
export const issueCertificate = (payload: IssuePayload) =>
  apiFetch<Certificate>("/documents/issue/", { method: "POST", body: JSON.stringify(payload) });
export interface CitizenOption {
  id: string; username: string; first_name: string; last_name: string; phone_number: string; panchayat_name: string | null;
}
export const searchCitizens = (q: string) =>
  apiFetch<Paginated<CitizenOption>>(`/users/?role=citizen&page_size=8&search=${encodeURIComponent(q)}`).then((d) => d.results || []);
export const revokeCertificate = (id: string, reason: string) =>
  apiFetch<Certificate>(`/documents/${id}/revoke/`, { method: "POST", body: JSON.stringify({ reason }) });

// ---------------------------------------------------------------- campaigns
export interface CampaignRecipient {
  id: string;
  phone_number: string;
  status: "pending" | "success" | "failed" | "busy" | "no_answer";
  attempted_at: string | null;
  duration: number | null;
  error_message: string | null;
}
export interface Campaign {
  id: string;
  name: string;
  message: string;
  scheduled_at: string;
  status: "scheduled" | "in_progress" | "completed" | "cancelled";
  auto_start: boolean;
  completed_calls: number;
  failed_calls: number;
  created_by_name: string | null;
  target_location: string | null;
  target_location_name: string | null;
  counts: { total: number; pending: number; success: number; failed: number; busy: number; no_answer: number };
  created_at: string;
}
export const fetchCampaigns = () =>
  apiFetch<Paginated<Campaign>>("/campaigns/?page_size=100&ordering=-created_at").then((d) => d.results || []);
export const createCampaign = (body: {
  name: string; message: string; scheduled_at: string; auto_start: boolean; target_location?: string | null; phone_numbers: string[];
}) => apiFetch<Campaign>("/campaigns/", { method: "POST", body: JSON.stringify(body) });
export const startCampaign = (id: string) => apiFetch<Campaign & { mode: string }>(`/campaigns/${id}/start/`, { method: "POST" });
export const retryFailedCalls = (id: string) =>
  apiFetch<Campaign & { retried: number }>(`/campaigns/${id}/retry-failed/`, { method: "POST" });
export const fetchCallMode = () => apiFetch<{ mode: "twilio" | "simulated" }>("/campaigns/provider/");
export const addRecipients = (id: string, body: { numbers?: string; location?: string }) =>
  apiFetch<{ added: number; invalid: number; duplicates: number; total_recipients: number }>(
    `/campaigns/${id}/add-recipients/`, { method: "POST", body: JSON.stringify(body) });
export const fetchRecipients = (id: string, status?: string) =>
  apiFetch<CampaignRecipient[]>(`/campaigns/${id}/recipients/${status ? `?status=${status}` : ""}`);
export const cancelCampaign = (id: string) => apiFetch(`/campaigns/${id}/cancel/`, { method: "POST" });

// ---------------------------------------------------------------- complaints (full records)
export interface ComplaintRecord {
  id: string;
  ticket_number: string;
  title: string;
  description: string;
  category: string;
  status: "pending" | "in_progress" | "resolved" | "escalated";
  priority: "low" | "medium" | "high" | "critical";
  location: string;
  location_name: string;
  citizen_name: string;
  citizen_phone: string;
  assigned_to_name: string | null;
  escalated_to: string | null;
  escalation_reason: string | null;
  resolution_notes: string | null;
  is_urban: boolean;
  attachments: { id: string; file: string; file_type: string; uploaded_at: string }[];
  history: { id: string; old_status: string; new_status: string; comments: string; changed_by_name: string | null; timestamp: string }[];
  due_at: string | null;
  auto_escalated: boolean;
  reopened_count: number;
  feedback_rating: number | null;
  feedback_text: string;
  // suggestions from the triage model; the official decides
  ai_category: string;
  ai_category_confidence: number | null;
  ai_priority: string;
  ai_reason: string;
  category_confirmed: boolean;
  // several citizens reporting the same problem
  duplicate_of: string | null;
  duplicate_of_ticket: string | null;
  supporters_count: number;
  reports_count: number;
  repeat_reports: { id: string; ticket_number: string; citizen_name: string; created_at: string }[];
  created_at: string;
  updated_at: string;
  resolved_at: string | null;
}
export const fetchComplaintRecords = (scope?: "district") =>
  apiFetch<Paginated<ComplaintRecord>>(`/complaints/?page_size=500&ordering=-created_at${scope ? `&scope=${scope}` : ""}`)
    .then((d) => d.results || []);
export const setComplaintStatus = (id: string, status: ComplaintRecord["status"], comments: string) =>
  apiFetch<ComplaintRecord>(`/complaints/${id}/`, { method: "PATCH", body: JSON.stringify({ status, comments }) });
/** Correct the category (teaches the model) or change the priority (moves the deadline). */
export const updateComplaintTriage = (id: string, patch: Partial<Pick<ComplaintRecord, "category" | "priority">>) =>
  apiFetch<ComplaintRecord>(`/complaints/${id}/`, { method: "PATCH", body: JSON.stringify(patch) });

// ---------------------------------------------------------------- news & notices
export interface NewsRecord {
  id: string;
  title: string;
  content: string;
  category: "announcement" | "scheme" | "event" | "alert" | "development";
  priority: "normal" | "important" | "urgent";
  target_audience: "all" | "gram_panchayat" | "urban";
  is_active: boolean;
  views_count: number;
  published_at: string;
  published_by_name: string | null;
  publishing_authority: string;
  location: string | null;
  location_name: string | null;
}
export type NewsPayload = Pick<NewsRecord, "title" | "content" | "category" | "priority" | "target_audience"> & { is_active?: boolean };
export const fetchNewsRecords = (activeOnly = false) =>
  apiFetch<Paginated<NewsRecord>>(`/news/?page_size=200&ordering=-published_at${activeOnly ? "&is_active=true" : ""}`)
    .then((d) => d.results || []);
export const createNews = (payload: NewsPayload) =>
  apiFetch<NewsRecord>("/news/", { method: "POST", body: JSON.stringify(payload) });
export const updateNews = (id: string, patch: Partial<NewsPayload>) =>
  apiFetch<NewsRecord>(`/news/${id}/`, { method: "PATCH", body: JSON.stringify(patch) });
export const deleteNews = (id: string) => apiFetch<void>(`/news/${id}/`, { method: "DELETE" });

// ---------------------------------------------------------------- jobs
export interface Vacancy {
  id: string;
  title: string;
  department: string;
  location: string;
  location_name: string;
  location_text: string;
  salary_range: string;
  eligibility: string;
  description: string;
  deadline: string;
  posted_at: string;
  total_positions: number;
  filled_positions: number;
  status: "open" | "closed" | "filled";
  posted_by_name: string | null;
  applied_count: number;
}
export type VacancyPayload = Pick<Vacancy, "title" | "department" | "location" | "location_text" | "salary_range" |
  "eligibility" | "description" | "deadline" | "total_positions"> & { status?: Vacancy["status"] };

export interface JobApplicationRecord {
  id: string;
  vacancy: string;
  vacancy_title: string;
  vacancy_department: string;
  applicant_name: string;
  applicant_phone: string;
  applicant_email: string;
  resume: string | null;
  resume_type?: string | null; // e.g. application/pdf; the signed link itself has no file ending
  cover_letter: string | null;
  status: "submitted" | "under_review" | "shortlisted" | "rejected" | "selected";
  applied_at: string;
  reviewed_at: string | null;
  reviewed_by_name: string | null;
  notes: string | null;
}

export const fetchVacancies = () =>
  apiFetch<Paginated<Vacancy>>("/job-vacancies/?page_size=200&ordering=-posted_at").then((d) => d.results || []);
export const createVacancy = (payload: VacancyPayload) =>
  apiFetch<Vacancy>("/job-vacancies/", { method: "POST", body: JSON.stringify(payload) });
export const updateVacancy = (id: string, patch: Partial<VacancyPayload>) =>
  apiFetch<Vacancy>(`/job-vacancies/${id}/`, { method: "PATCH", body: JSON.stringify(patch) });
export const fetchApplications = (params: { vacancy?: string; status?: string } = {}) =>
  apiFetch<Paginated<JobApplicationRecord>>(
    `/job-applications/?page_size=500&ordering=-applied_at${params.vacancy ? `&vacancy=${params.vacancy}` : ""}${params.status ? `&status=${params.status}` : ""}`,
  ).then((d) => d.results || []);
export const updateApplication = (id: string, patch: { status?: JobApplicationRecord["status"]; notes?: string }) =>
  apiFetch<JobApplicationRecord>(`/job-applications/${id}/`, { method: "PATCH", body: JSON.stringify(patch) });

export interface LocationOption { id: string; name: string; taluka: string | null; latitude: string; longitude: string; type: string }
export const fetchLocationOptions = () =>
  apiFetch<Paginated<LocationOption>>("/locations/?page_size=500").then((d) => d.results || []);

// ---------------------------------------------------------------- accounts
export const changePassword = (payload: {
  old_password: string; new_password: string; first_name?: string; last_name?: string; phone_number?: string;
}) => apiFetch<{ changed: boolean }>("/auth/change-password/", { method: "POST", body: JSON.stringify(payload) });

// one row per village: its Gram Panchayat login (if any) and the complaints still open in its queue
export interface PanchayatAccount {
  location: string;
  village: string;
  taluka: string | null;
  panchayat_name: string | null;
  user_id: string | null;
  username: string | null;
  name: string;
  phone_number: string;
  last_login: string | null;
  must_change_password: boolean;
  open_complaints: number;
}
export interface NewPassword { username: string; password: string; user_id?: string; village?: string }

export const fetchPanchayatAccounts = () => apiFetch<PanchayatAccount[]>("/panchayat-accounts/");
export const createPanchayatAccount = (location: string) =>
  apiFetch<NewPassword>("/panchayat-accounts/", { method: "POST", body: JSON.stringify({ location }) });
export const resetPanchayatPassword = (userId: string) =>
  apiFetch<NewPassword>(`/panchayat-accounts/${userId}/reset-password/`, { method: "POST" });
