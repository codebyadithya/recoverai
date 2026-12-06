import { ErrorState } from "./ErrorState";
import type { ApiError } from "../../lib/api-error";

interface Props {
  error: ApiError;
  title: string;
  onRetry?: () => void;
  /** Overrides the default user message for this error. */
  message?: string;
}

/** ErrorState for API failures: offers Retry only when the failure is transient. */
export function ApiErrorState({ error, title, onRetry, message }: Props) {
  return <ErrorState title={title} message={message ?? error.userMessage} details={error.detail ?? error.message} onRetry={error.retryable ? onRetry : undefined} />;
}
