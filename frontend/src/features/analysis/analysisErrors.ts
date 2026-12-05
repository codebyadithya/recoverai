import { ApiError } from "../../lib/api-error";

/** User-facing analysis errors. Backend 4xx messages are shown (safe by contract); 5xx use fixed text. */
export function describeAnalysisError(err: ApiError): { title: string; message: string; retryable: boolean } {
  if (err.kind === "parse") return { title: "Unreadable analysis", message: "The backend returned an analysis we couldn't read. Nothing has been changed.", retryable: true };
  if (err.kind === "timeout") return { title: "Analysis is taking too long", message: "The request timed out. The analysis may still complete; check again shortly.", retryable: true };
  if (err.kind === "network") return { title: "Can't reach RecoverAI", message: err.userMessage, retryable: true };
  switch (err.status) {
    case 404:
      return { title: "Not found", message: "The analysis, voice session or analysis endpoint was not found. The analysis backend may not be available yet.", retryable: false };
    case 409:
      return { title: "Request conflict", message: err.detail ?? "This request conflicts with an existing analysis.", retryable: false };
    case 429:
      return { title: "Analysis service is busy", message: "The AI analysis service is rate limited right now. Please try again in a moment.", retryable: true };
    case 502:
    case 503:
    case 504:
      return { title: "AI provider unavailable", message: "The AI analysis provider is temporarily unavailable. Please try again shortly.", retryable: true };
  }
  if (err.status !== null && err.status >= 400 && err.status < 500) {
    return { title: "Analysis can't be run", message: err.detail ?? err.userMessage, retryable: false };
  }
  return { title: "Analysis failed", message: "The backend couldn't complete the analysis. Please try again shortly.", retryable: true };
}
