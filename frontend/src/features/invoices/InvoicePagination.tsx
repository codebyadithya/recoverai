import { ChevronLeft, ChevronRight } from "lucide-react";
import { Button } from "../../components/ui/Button";

interface Props {
  total: number;
  limit: number;
  offset: number;
  onPage: (offset: number) => void;
  /** Singular noun for the counted records (default "invoice"). */
  noun?: string;
}

/** Driven entirely by the backend's total/limit/offset. */
export function InvoicePagination({ total, limit, offset, onPage, noun = "invoice" }: Props) {
  const page = Math.floor(offset / limit) + 1;
  const pages = Math.max(1, Math.ceil(total / limit));
  const from = total === 0 ? 0 : offset + 1;
  const to = Math.min(offset + limit, total);
  return (
    <nav aria-label="Pagination" className="flex flex-col gap-3 border-t border-line px-4 py-3 text-sm sm:flex-row sm:items-center sm:justify-between">
      <p className="text-muted" aria-live="polite">
        Showing {from}–{to} of {total} {total === 1 ? noun : `${noun}s`} · {limit} per page
      </p>
      <div className="flex items-center gap-3">
        <span className="text-muted">Page {page} of {pages}</span>
        <Button variant="outline" size="sm" disabled={offset <= 0} icon={<ChevronLeft className="size-3.5" aria-hidden="true" />} onClick={() => onPage(Math.max(0, offset - limit))}>Previous</Button>
        <Button variant="outline" size="sm" disabled={offset + limit >= total} onClick={() => onPage(offset + limit)}>
          Next <ChevronRight className="size-3.5" aria-hidden="true" />
        </Button>
      </div>
    </nav>
  );
}
