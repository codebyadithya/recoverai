import { ApiError } from "./api-error";
import { isVoiceAnalysis } from "../types/analysis";
import type { VoiceAnalysis } from "../types/analysis";
import type { LanguagesResponse } from "../types/language";
import type {
  CreateTaskPayload,
  DashboardSummary,
  HealthResponse,
  ImportResponse,
  Invoice,
  InvoiceListParams,
  InvoiceTimelineEvent,
  ListParams,
  PaginatedResponse,
  ResolutionTask,
  SeedResponse,
  CreateVoiceSessionPayload,
  StoredTranscriptEntry,
  SubmitTranscriptPayload,
  VoiceSession,
  VoiceSessionCreated,
} from "../types/api";

export const API_BASE_URL: string = (
  (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? "http://127.0.0.1:8000"
).replace(/\/+$/, "");

const DEFAULT_TIMEOUT_MS = 10_000;

export interface RequestOptions {
  method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  /** JSON-serialised unless it is FormData, which is sent as multipart (browser sets the boundary). */
  body?: unknown;
  /** Extra request headers (e.g. Idempotency-Key). Content-Type is managed by the client. */
  headers?: Record<string, string>;
  query?: Record<string, string | number | boolean | undefined | null>;
  signal?: AbortSignal;
  timeoutMs?: number;
}

export function buildUrl(path: string, query?: RequestOptions["query"]): string {
  const url = new URL(`${API_BASE_URL}${path.startsWith("/") ? path : `/${path}`}`);
  if (query) {
    for (const [k, v] of Object.entries(query)) {
      if (v !== undefined && v !== null) url.searchParams.set(k, String(v));
    }
  }
  return url.toString();
}

interface ErrorInfo { detail: string | null; code: string | null }

/** Extract a short, string-only message and code from an error body ({error:{code,message}} or FastAPI {detail}). */
function extractError(body: unknown): ErrorInfo {
  if (body && typeof body === "object" && "error" in body) {
    const e = (body as { error: unknown }).error;
    if (e && typeof e === "object") {
      const { message, code, details } = e as { message?: unknown; code?: unknown; details?: unknown };
      let detail = typeof message === "string" ? message : "";
      if (Array.isArray(details)) {
        const fields = details
          .map((d) => (d && typeof d === "object" && "message" in d ? String((d as { message: unknown }).message) : ""))
          .filter(Boolean)
          .join("; ");
        if (fields) detail = detail ? `${detail}: ${fields}` : fields;
      }
      return { detail: detail.slice(0, 300) || null, code: typeof code === "string" ? code : null };
    }
  }
  return { detail: extractDetail(body), code: null };
}

/** Extract a short, string-only detail from an error body. Returns null if none. */
function extractDetail(body: unknown): string | null {
  if (typeof body === "string") return body.slice(0, 300) || null;
  if (body && typeof body === "object" && "detail" in body) {
    const d = (body as { detail: unknown }).detail;
    if (typeof d === "string") return d.slice(0, 300);
    if (Array.isArray(d)) {
      return d
        .map((e) => (e && typeof e === "object" && "msg" in e ? String((e as { msg: unknown }).msg) : ""))
        .filter(Boolean)
        .join("; ")
        .slice(0, 300) || null;
    }
  }
  return null;
}

export async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { method = "GET", body, query, signal, timeoutMs = DEFAULT_TIMEOUT_MS, headers } = options;
  const isForm = typeof FormData !== "undefined" && body instanceof FormData;

  const controller = new AbortController();
  let timedOut = false;
  const timer = setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, timeoutMs);
  const onExternalAbort = () => controller.abort();
  if (signal) {
    if (signal.aborted) controller.abort();
    else signal.addEventListener("abort", onExternalAbort, { once: true });
  }

  try {
    let response: Response;
    try {
      response = await fetch(buildUrl(path, query), {
        method,
        headers: {
          Accept: "application/json",
          ...headers,
          // Never set Content-Type for FormData: the browser adds the multipart boundary.
          ...(body !== undefined && !isForm ? { "Content-Type": "application/json" } : {}),
        },
        body: body === undefined ? undefined : isForm ? (body as FormData) : JSON.stringify(body),
        signal: controller.signal,
      });
    } catch {
      if (timedOut) throw new ApiError("timeout", "Request timed out");
      if (signal?.aborted) throw new ApiError("aborted", "Request aborted");
      throw new ApiError("network", "Network error");
    }

    const text = await response.text().catch(() => "");
    let parsed: unknown = undefined;
    let parseFailed = false;
    if (text) {
      try {
        parsed = JSON.parse(text);
      } catch {
        parseFailed = true;
      }
    }

    if (!response.ok) {
      const info = parseFailed ? { detail: extractDetail(text), code: null } : extractError(parsed);
      throw new ApiError("http", `HTTP ${response.status}`, response.status, info.detail, info.code);
    }
    if (parseFailed) throw new ApiError("parse", "Invalid JSON in response", response.status);
    return parsed as T;
  } finally {
    clearTimeout(timer);
    signal?.removeEventListener("abort", onExternalAbort);
  }
}

// --- Endpoints -------------------------------------------------------------
// B1 endpoints (health, invoices list/detail/seed, tasks) are in docs/API_CONTRACT.md.
// B2 endpoints (dashboard summary, import, filters, timeline) are NOT yet in the contract on
// origin/feature/backend-foundation; their shapes follow the F2 spec. Until the backend
// implements them they surface as ApiError (404/405/422); nothing is simulated.

const IMPORT_TIMEOUT_MS = 60_000;
const VOICE_CREATE_TIMEOUT_MS = 20_000;
// Model analysis can take a while when the backend runs it synchronously.
const ANALYSE_TIMEOUT_MS = 120_000;

function asAnalysis(v: unknown): VoiceAnalysis {
  if (!isVoiceAnalysis(v)) throw new ApiError("parse", "Unexpected analysis response");
  return v;
}

type ReqOpts = { signal?: AbortSignal };

/** Drop empty strings / false booleans so they are not sent as filters. */
function cleanQuery(params: object): NonNullable<RequestOptions["query"]> {
  const out: NonNullable<RequestOptions["query"]> = {};
  for (const [k, v] of Object.entries(params as Record<string, unknown>)) {
    if (v === undefined || v === null || v === "" || v === false) continue;
    if (typeof v === "string" || typeof v === "number" || typeof v === "boolean") out[k] = v;
  }
  return out;
}

export const api = {
  getHealth: (signal?: AbortSignal) => request<HealthResponse>("/api/health", { signal }),

  getDashboardSummary: (options: ReqOpts = {}) =>
    request<DashboardSummary>("/api/dashboard/summary", { signal: options.signal }),

  getInvoices: (params: InvoiceListParams = {}, options: ReqOpts | AbortSignal = {}) =>
    request<PaginatedResponse<Invoice>>("/api/invoices", {
      query: cleanQuery(params),
      signal: options instanceof AbortSignal ? options : options.signal,
    }),

  getInvoice: (id: string, options: ReqOpts | AbortSignal = {}) =>
    request<Invoice>(`/api/invoices/${encodeURIComponent(id)}`, {
      signal: options instanceof AbortSignal ? options : options.signal,
    }),

  importInvoices: (file: File, options: ReqOpts = {}) => {
    const formData = new FormData();
    formData.append("file", file);
    return request<ImportResponse>("/api/invoices/import", {
      method: "POST",
      body: formData,
      signal: options.signal,
      timeoutMs: IMPORT_TIMEOUT_MS,
    });
  },

  seedDemoInvoices: (options: ReqOpts = {}) =>
    request<SeedResponse>("/api/invoices/seed", { method: "POST", signal: options.signal }),

  getInvoiceTimeline: (id: string, params: ListParams = {}, options: ReqOpts = {}) =>
    request<PaginatedResponse<InvoiceTimelineEvent>>(`/api/invoices/${encodeURIComponent(id)}/timeline`, {
      query: cleanQuery(params),
      signal: options.signal,
    }),

  // --- Voice (B3, contract shapes assumed; see types/voice.ts) ---
  createVoiceSession: (payload: CreateVoiceSessionPayload, idempotencyKey: string, options: ReqOpts = {}) =>
    request<VoiceSessionCreated>("/api/voice/sessions", {
      method: "POST",
      body: payload,
      headers: { "Idempotency-Key": idempotencyKey },
      signal: options.signal,
      timeoutMs: VOICE_CREATE_TIMEOUT_MS,
    }),

  getVoiceLanguages: (options: ReqOpts = {}) =>
    request<LanguagesResponse>("/api/voice/languages", { signal: options.signal }),

  getVoiceSession: (sessionId: string, options: ReqOpts = {}) =>
    request<VoiceSession>(`/api/voice/sessions/${encodeURIComponent(sessionId)}`, { signal: options.signal }),

  submitTranscriptEntry: (sessionId: string, payload: SubmitTranscriptPayload, options: ReqOpts = {}) =>
    request<StoredTranscriptEntry>(`/api/voice/sessions/${encodeURIComponent(sessionId)}/transcript`, {
      method: "POST",
      body: payload,
      signal: options.signal,
    }),

  getVoiceTranscript: (sessionId: string, params: ListParams = {}, options: ReqOpts = {}) =>
    request<PaginatedResponse<StoredTranscriptEntry>>(`/api/voice/sessions/${encodeURIComponent(sessionId)}/transcript`, {
      query: cleanQuery(params),
      signal: options.signal,
    }),

  // --- Analysis (B4, contract shapes assumed; see types/analysis.ts) ---
  analyseVoiceSession: (sessionId: string, idempotencyKey: string, options: ReqOpts = {}) =>
    request<unknown>(`/api/voice/sessions/${encodeURIComponent(sessionId)}/analyze`, {
      method: "POST",
      headers: { "Idempotency-Key": idempotencyKey },
      signal: options.signal,
      timeoutMs: ANALYSE_TIMEOUT_MS,
    }).then(asAnalysis),

  /** Resolves to null when the session has no analysis yet (404). */
  getVoiceSessionAnalysis: (sessionId: string, options: ReqOpts = {}) =>
    request<unknown>(`/api/voice/sessions/${encodeURIComponent(sessionId)}/analysis`, { signal: options.signal }).then(asAnalysis, (e: unknown) => {
      if (e instanceof ApiError && e.status === 404) return null;
      throw e;
    }),

  getAnalysis: (analysisId: string, options: ReqOpts = {}) =>
    request<unknown>(`/api/analyses/${encodeURIComponent(analysisId)}`, { signal: options.signal }).then(asAnalysis),

  getTasks: (params: ListParams = {}, signal?: AbortSignal) =>
    request<PaginatedResponse<ResolutionTask>>("/api/tasks", { query: { ...params }, signal }),

  createTask: (payload: CreateTaskPayload, signal?: AbortSignal) =>
    request<ResolutionTask>("/api/tasks", { method: "POST", body: payload, signal }),
};

export const {
  getHealth,
  getDashboardSummary,
  getInvoices,
  getInvoice,
  importInvoices,
  seedDemoInvoices,
  getInvoiceTimeline,
  createVoiceSession,
  getVoiceSession,
  getVoiceLanguages,
  submitTranscriptEntry,
  getVoiceTranscript,
  analyseVoiceSession,
  getVoiceSessionAnalysis,
  getAnalysis,
  getTasks,
  createTask,
} = api;
