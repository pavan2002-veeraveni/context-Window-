const API_BASE = import.meta.env.VITE_API_BASE_URL || "http://localhost:8000/api/v1";
const TOKEN_STORAGE_KEY = "cw_access_token";

export type UserRole = "admin" | "operator" | "viewer";

export interface AuthUser {
  id: string;
  username: string;
  full_name: string;
  role: UserRole;
  is_active: boolean;
  permissions: string[];
  created_at: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
  user: AuthUser;
}

export interface Turn {
  id: string;
  sequence_no: number;
  role: "user" | "assistant";
  content: string;
  token_count: number;
  created_at: string;
}

export interface Conversation {
  id: string;
  title: string;
  system_prompt: string;
  rolling_summary: string;
  context_ceiling: number;
  completion_reserve: number;
  summary_max_tokens: number;
  created_by: string | null;
  created_at: string;
  updated_at: string;
  turns: Turn[];
}

export interface WindowAccounting {
  tokenizer: string;
  context_ceiling: number;
  completion_reserve: number;
  system_tokens: number;
  summary_tokens: number;
  history_tokens: number;
  input_tokens: number;
  total_reserved_usage: number;
  free_tokens: number;
  fits: boolean;
}

export interface FitResponse {
  raw_accounting: WindowAccounting;
  fitted: {
    messages: { role: string; content: string }[];
    kept_history: { role: string; content: string }[];
    evicted_history: { role: string; content: string }[];
    eviction_log: { turn_index: number; roles: string[]; tokens_freed: number; reason: string }[];
    accounting: WindowAccounting;
  };
  rolling_summary: string;
  system_prompt: string;
}

export interface AssessmentRun {
  id: string;
  task_name: string;
  status: string;
  tokenizer_name: string;
  config_json: Record<string, unknown>;
  result_json: Record<string, any>;
  error_message: string | null;
  created_by: string | null;
  created_at: string;
  completed_at: string | null;
}

export function getStoredToken(): string | null {
  try {
    return localStorage.getItem(TOKEN_STORAGE_KEY);
  } catch {
    return null;
  }
}

export function setStoredToken(token: string | null): void {
  try {
    if (token) localStorage.setItem(TOKEN_STORAGE_KEY, token);
    else localStorage.removeItem(TOKEN_STORAGE_KEY);
  } catch {
    // ignore storage errors
  }
}

async function request<T>(path: string, options?: RequestInit, requireAuth = true): Promise<T> {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 15000);
  const token = getStoredToken();
  const authHeaders: Record<string, string> = {};
  if (requireAuth && token) {
    authHeaders["Authorization"] = `Bearer ${token}`;
  }

  try {
    const res = await fetch(`${API_BASE}${path}`, {
      ...options,
      signal: controller.signal,
      headers: {
        "Content-Type": "application/json",
        ...authHeaders,
        ...(options?.headers || {}),
      },
    });
    if (!res.ok) {
      let detail = `HTTP ${res.status}`;
      try {
        const body = await res.json();
        if (body.detail) detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
      } catch {
        // ignore JSON parse error
      }
      const err: any = new Error(detail);
      err.status = res.status;
      throw err;
    }
    return (await res.json()) as T;
  } catch (err: any) {
    if (err?.name === "AbortError") {
      throw new Error("Request timed out after 15s. Check backend availability.");
    }
    throw err;
  } finally {
    clearTimeout(timeout);
  }
}

async function downloadWithAuth(path: string, filename: string): Promise<void> {
  const token = getStoredToken();
  const res = await fetch(`${API_BASE}${path}`, {
    headers: token ? { Authorization: `Bearer ${token}` } : {},
  });
  if (!res.ok) {
    throw new Error(`Export failed (HTTP ${res.status})`);
  }
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

export const api = {
  // Public
  ready: () => request<{ status: string; database: string; tokenizer: string }>("/ready", undefined, false),

  // Auth & RBAC
  login: (payload: { username: string; password: string }) =>
    request<TokenResponse>("/auth/login", { method: "POST", body: JSON.stringify(payload) }, false),
  register: (payload: { username: string; full_name: string; password: string }) =>
    request<TokenResponse>("/auth/register", { method: "POST", body: JSON.stringify(payload) }, false),
  me: () => request<AuthUser>("/auth/me"),
  logout: () => request<{ status: string; message: string }>("/auth/logout", { method: "POST" }),
  listUsers: () => request<AuthUser[]>("/auth/users"),
  updateUserRole: (id: string, payload: { role: UserRole; is_active?: boolean }) =>
    request<AuthUser>(`/auth/users/${id}/role`, { method: "PATCH", body: JSON.stringify(payload) }),

  // Conversations & Windowing
  listConversations: () => request<Conversation[]>("/conversations"),
  createConversation: (payload: {
    title: string;
    system_prompt: string;
    context_ceiling: number;
    completion_reserve: number;
    summary_max_tokens: number;
  }) => request<Conversation>("/conversations", { method: "POST", body: JSON.stringify(payload) }),
  updateLimits: (
    id: string,
    payload: { context_ceiling: number; completion_reserve: number; summary_max_tokens: number }
  ) => request<Conversation>(`/conversations/${id}/limits`, { method: "PATCH", body: JSON.stringify(payload) }),
  appendTurn: (id: string, payload: { role: "user" | "assistant"; content: string }) =>
    request<Turn>(`/conversations/${id}/turns`, { method: "POST", body: JSON.stringify(payload) }),
  fitWindow: (payload: {
    conversation_id: string;
    use_rolling_summary: boolean;
    context_ceiling?: number;
    completion_reserve?: number;
    summary_max_tokens?: number;
  }) => request<FitResponse>("/window/fit", { method: "POST", body: JSON.stringify(payload) }),

  // Runs & Traces
  startRun: (payload: {
    task: "task1" | "task2" | "task3" | "task4" | "task5" | "guardrails" | "all";
    context_ceiling?: number;
    completion_reserve?: number;
    summary_max_tokens?: number;
    total_turns?: number;
  }) => request<AssessmentRun>("/runs", { method: "POST", body: JSON.stringify(payload) }),
  listRuns: () => request<AssessmentRun[]>("/runs"),
  getRun: (id: string) => request<AssessmentRun>(`/runs/${id}`),
  getRunTraces: (id: string) => request<{ run_id: string; task_name: string; count: number; events: any[] }>(`/runs/${id}/traces`),
  exportTraceFile: (id: string) => downloadWithAuth(`/runs/${id}/export`, `trace-${id}.json`),
};
