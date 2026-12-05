export type ApiErrorKind = "network" | "timeout" | "aborted" | "http" | "parse";

export class ApiError extends Error {
  readonly kind: ApiErrorKind;
  readonly status: number | null;
  /** Sanitised server detail; safe to show in development only. */
  readonly detail: string | null;
  /** Backend error-envelope code, e.g. "SEED_DISABLED" or "INVOICE_NOT_FOUND". */
  readonly code: string | null;

  constructor(kind: ApiErrorKind, message: string, status: number | null = null, detail: string | null = null, code: string | null = null) {
    super(message);
    this.code = code;
    this.name = "ApiError";
    this.kind = kind;
    this.status = status;
    this.detail = detail;
  }

  /** Whether trying the same request again could plausibly succeed (transient failures only). */
  get retryable(): boolean {
    if (this.kind === "aborted") return false;
    if (this.kind !== "http") return true;
    return this.status === 429 || (this.status !== null && this.status >= 500);
  }

  /** User-facing text. Never includes stack traces or raw provider output. */
  get userMessage(): string {
    switch (this.kind) {
      case "network":
        return "We couldn't reach the RecoverAI backend. Check that it is running and try again.";
      case "timeout":
        return "The backend took too long to respond. Please try again.";
      case "aborted":
        return "The request was cancelled.";
      case "parse":
        return "The backend returned a response we couldn't read.";
      case "http":
        if (this.status === 404) return "The requested resource was not found.";
        if (this.status === 401 || this.status === 403) return "You don't have permission to do this.";
        if (this.status === 409) return "This conflicts with the current state of the record. Refresh and review before trying again.";
        if (this.status === 429) return "Too many requests right now. Please wait a moment and try again.";
        if (this.status === 400 || this.status === 422) return "The request was rejected as invalid. Please review the input.";
        if (this.status === 503) return "A backend service is temporarily unavailable. Please try again shortly.";
        if (this.status !== null && this.status >= 500) return "The backend encountered an error. Please try again shortly.";
        return "The request could not be completed.";
    }
  }
}

export function toApiError(err: unknown): ApiError {
  return err instanceof ApiError ? err : new ApiError("network", "Unexpected error");
}
