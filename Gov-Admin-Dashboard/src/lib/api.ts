// Low-level API client: base URL, auth headers, token refresh and readable errors.
// Feature calls live in adminApi.ts.

// The built dashboard is served by Django itself (at http://localhost:8000/ and at the ngrok address), so it
// calls the API on its own address. The dev server (npm run dev, port 5173) talks to Django on port 8000.
export const API_BASE_URL =
  import.meta.env.VITE_API_URL?.replace(/\/+$/, "") || (import.meta.env.DEV ? "http://localhost:8000/api" : "/api");
// where uploaded files (resumes, photos) are served from
export const API_ORIGIN = API_BASE_URL.replace(/\/api$/, "");

function getAuthHeaders(): Record<string, string> {
  const token = localStorage.getItem("accessToken");
  return token ? { Authorization: `Bearer ${token}` } : {};
}

function clearSession() {
  localStorage.removeItem("accessToken");
  localStorage.removeItem("refreshToken");
  localStorage.removeItem("currentUser");
}

// One refresh at a time, shared by every request that hit a 401 together.
let refreshing: Promise<boolean> | null = null;
function refreshAccessToken(): Promise<boolean> {
  const refresh = localStorage.getItem("refreshToken");
  if (!refresh) return Promise.resolve(false);
  refreshing ??= fetch(`${API_BASE_URL}/auth/token/refresh/`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ refresh }),
  })
    .then(async (r) => {
      if (!r.ok) return false;
      const data = await r.json();
      localStorage.setItem("accessToken", data.access);
      if (data.refresh) localStorage.setItem("refreshToken", data.refresh); // rotated
      return true;
    })
    .catch(() => false)
    .finally(() => { refreshing = null; });
  return refreshing;
}

function messageFrom(text: string, status: number) {
  try {
    const data = JSON.parse(text);
    const first = data?.error || data?.detail || Object.values(data || {}).flat()[0];
    if (typeof first === "string") return first;
  } catch {
    // not JSON - fall through
  }
  return text && text.length < 300 ? text : `Request failed (${status})`;
}

export async function apiFetch<T>(path: string, options: RequestInit = {}, retried = false): Promise<T> {
  const res = await fetch(path.startsWith("http") ? path : `${API_BASE_URL}${path}`, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      ...getAuthHeaders(),
      ...(options.headers || {}),
    },
  });

  if (res.status === 401 && !path.includes("/auth/token")) {
    if (!retried && (await refreshAccessToken())) return apiFetch<T>(path, options, true);
    clearSession();
    if (!window.location.pathname.startsWith("/login")) window.location.assign("/login");
    throw new Error("Your session has ended. Please log in again.");
  }

  if (!res.ok) {
    throw new Error(messageFrom(await res.text().catch(() => ""), res.status));
  }
  if (res.status === 204) return undefined as T;
  const text = await res.text();
  return (text ? JSON.parse(text) : undefined) as T;
}

// ---------------------------------------------------------------- auth
export interface AuthenticatedUser {
  id: string;
  username: string;
  email: string;
  phone_number: string;
  first_name: string;
  last_name: string;
  role: "gram_panchayat_admin" | "zilla_parishad_admin" | "citizen" | "department_official";
  panchayat: string | null;
  panchayat_name?: string | null;
  // a password someone else made (new panchayat login, reset by the ZP): a new one is asked for first
  must_change_password?: boolean;
}

export async function login(username: string, password: string) {
  // "dashboard": only officials' accounts sign in here; a mobile number means the official account with it
  const tokens = await apiFetch<{ access: string; refresh: string }>("/auth/token/", {
    method: "POST",
    body: JSON.stringify({ username, password, platform: "dashboard" }),
  });
  localStorage.setItem("accessToken", tokens.access);
  localStorage.setItem("refreshToken", tokens.refresh);
  const user = await apiFetch<AuthenticatedUser>("/users/me/");
  localStorage.setItem("currentUser", JSON.stringify(user));
  return { ...tokens, user };
}

export function logout() {
  clearSession();
}

export async function getCurrentUser(): Promise<AuthenticatedUser | null> {
  if (!localStorage.getItem("accessToken")) return null;
  try {
    const user = await apiFetch<AuthenticatedUser>("/users/me/");
    localStorage.setItem("currentUser", JSON.stringify(user));
    return user;
  } catch {
    clearSession();
    return null;
  }
}

// ---------------------------------------------------------------- complaint actions
export const resolveComplaint = (id: string, resolutionNotes: string) =>
  apiFetch<void>(`/complaints/${id}/resolve/`, { method: "POST", body: JSON.stringify({ resolution_notes: resolutionNotes }) });

export const escalateComplaint = (id: string, reason: string) =>
  apiFetch<void>(`/complaints/${id}/escalate/`, { method: "POST", body: JSON.stringify({ reason }) });
