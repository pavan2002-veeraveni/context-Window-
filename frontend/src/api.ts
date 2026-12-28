const API_BASE = import.meta.env.VITE_API_BASE_URL || "http://localhost:8000/api/v1";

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
  created_at: string;
  completed_at: string | null;
}

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 15000);
  try {
    const res = await fetch(`${API_BASE}${path}`, {
      ...options,
      signal: controller.signal,
      headers: {
        "Content-Type": "application/json",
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
      throw new Error(detail);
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

export const api = {
  ready: () => request<{ status: string; database: string; tokenizer: string }>("/ready"),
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
  exportTraceUrl: (id: string) => `${API_BASE}/runs/${id}/export`,
};
