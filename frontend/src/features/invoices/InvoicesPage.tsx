import { useCallback, useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { ArrowDown, ArrowUp, Database, FileText, RotateCw, Search, SlidersHorizontal, Upload, X } from "lucide-react";
import { PageContainer } from "../../components/ui/PageContainer";
import { PageHeader } from "../../components/layout/PageHeader";
import { Button } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { EmptyState } from "../../components/ui/EmptyState";
import { ApiErrorState } from "../../components/ui/ApiErrorState";
import { LoadingState } from "../../components/ui/LoadingState";
import { ConfirmDialog } from "../../components/shared/ConfirmDialog";
import { useApiQuery } from "../../hooks/useApiQuery";
import { useDebouncedValue } from "../../hooks/useDebouncedValue";
import { getInvoices, seedDemoInvoices } from "../../lib/api";
import { toApiError } from "../../lib/api-error";
import { humanizeEnum } from "../../lib/utils";
import { INVOICE_SORT_FIELDS } from "../../types/invoice";
import type { InvoiceSortField } from "../../types/invoice";
import type { ImportResponse } from "../../types/import";
import { CsvImportDialog } from "./CsvImportDialog";
import { InvoiceFilters } from "./InvoiceFilters";
import { InvoicePagination } from "./InvoicePagination";
import { InvoiceTable } from "./InvoiceTable";
import { Notice } from "./Notice";
import type { NoticeValue } from "./Notice";
import { PAGE_SIZE, SORT_LABELS, SOURCE_LABELS, hasActiveFilters, parseInvoiceQuery, pickFilters, toSearchParams } from "./invoiceQuery";
import type { FilterValues } from "./invoiceQuery";

const SEARCH_DEBOUNCE_MS = 300;

export function InvoicesPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const params = useMemo(() => parseInvoiceQuery(searchParams), [searchParams]);
  const queryKey = toSearchParams(params).toString();

  const [searchText, setSearchText] = useState(params.search ?? "");
  const debouncedSearch = useDebouncedValue(searchText.trim(), SEARCH_DEBOUNCE_MS);
  const [showFilters, setShowFilters] = useState(false);
  const [importOpen, setImportOpen] = useState(false);
  const [confirmSeed, setConfirmSeed] = useState(false);
  const [seeding, setSeeding] = useState(false);
  const [notice, setNotice] = useState<NoticeValue | null>(null);

  const { state, retry } = useApiQuery((signal) => getInvoices({ ...params, limit: PAGE_SIZE }, { signal }), [queryKey]);

  const update = useCallback(
    (next: typeof params, replace = false) => setSearchParams(toSearchParams(next), { replace }),
    [setSearchParams],
  );

  // Backend-driven search: debounced, and paging resets to the first page.
  useEffect(() => {
    if (debouncedSearch === (params.search ?? "")) return;
    update({ ...params, search: debouncedSearch || undefined, offset: undefined }, true);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [debouncedSearch]);

  // Keep the box in sync if the URL changes from elsewhere (e.g. a dashboard link or Reset).
  useEffect(() => setSearchText((cur) => (cur.trim() === (params.search ?? "") ? cur : (params.search ?? ""))), [params.search]);

  const applyFilters = (f: FilterValues) => update({ ...params, ...f, offset: undefined });
  const reset = () => {
    setSearchText("");
    update({ sort_by: params.sort_by, sort_order: params.sort_order });
  };

  const onImported = (r: ImportResponse) => {
    retry();
    setNotice({
      tone: "success",
      text: `Import finished: ${r.created_count} imported, ${r.skipped_existing_count + r.skipped_duplicate_in_file_count} skipped as duplicates, ${r.rejected_count} rejected.`,
    });
  };

  const runSeed = async () => {
    if (seeding) return;
    setSeeding(true);
    try {
      const r = await seedDemoInvoices();
      setConfirmSeed(false);
      retry();
      setNotice({ tone: "success", text: `Demo invoices loaded: ${r.inserted_count} added, ${r.skipped_count} already existed (${r.total_count} in the demo set).` });
    } catch (e) {
      const err = toApiError(e);
      setConfirmSeed(false);
      setNotice({
        tone: "error",
        text: err.status === 403 || err.code === "SEED_DISABLED" ? "Demo data seeding is currently disabled." : `Demo invoices could not be loaded. ${err.userMessage}`,
      });
    } finally {
      setSeeding(false);
    }
  };

  const filtersActive = hasActiveFilters(params);
  const chips: Array<{ key: string; label: string; clear: () => void }> = [];
  const chip = (key: keyof FilterValues | "search", label: string) =>
    chips.push({ key, label, clear: () => update({ ...params, [key]: undefined, offset: undefined }) });
  if (params.search) chip("search", `Search: ${params.search}`);
  if (params.payment_status) chip("payment_status", `Payment: ${humanizeEnum(params.payment_status)}`);
  if (params.workflow_status) chip("workflow_status", `Workflow: ${humanizeEnum(params.workflow_status)}`);
  if (params.blocker_type) chip("blocker_type", `Blocker: ${humanizeEnum(params.blocker_type)}`);
  if (params.source) chip("source", `Source: ${SOURCE_LABELS[params.source]}`);
  if (params.overdue_only) chip("overdue_only", "Overdue only");
  if (params.due_date_from) chip("due_date_from", `Due from ${params.due_date_from}`);
  if (params.due_date_to) chip("due_date_to", `Due to ${params.due_date_to}`);

  const sortOrder = params.sort_order ?? "asc";

  return (
    <PageContainer>
      <PageHeader
        title="Invoices"
        description="Manage outstanding receivables, track payment status and resolve invoice-related delays."
        actions={
          <div className="flex flex-wrap gap-2">
            <Button icon={<Upload className="size-4" aria-hidden="true" />} onClick={() => setImportOpen(true)}>Import CSV</Button>
            <Button variant="outline" icon={<Database className="size-4" aria-hidden="true" />} onClick={() => setConfirmSeed(true)}>Load Demo Invoices</Button>
            <Button variant="outline" icon={<RotateCw className="size-4" aria-hidden="true" />} onClick={retry} loading={state.status === "loading"}>Refresh</Button>
          </div>
        }
      />

      <Notice notice={notice} onDismiss={() => setNotice(null)} />

      <div className="flex flex-col gap-3 lg:flex-row lg:items-center">
        <div className="relative flex-1">
          <label htmlFor="invoice-search" className="sr-only">Search invoices</label>
          <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted" aria-hidden="true" />
          <input
            id="invoice-search"
            type="search"
            value={searchText}
            onChange={(e) => setSearchText(e.target.value)}
            placeholder="Search by invoice number, customer or contact"
            className="h-10 w-full rounded-md border border-line bg-card pl-9 pr-3 text-sm"
          />
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <label htmlFor="invoice-sort" className="text-sm text-muted">Sort by</label>
          <select
            id="invoice-sort"
            className="h-10 rounded-md border border-line bg-card px-3 text-sm"
            value={params.sort_by ?? ""}
            onChange={(e) => {
              const v = e.target.value as InvoiceSortField | "";
              update({ ...params, sort_by: v || undefined, sort_order: v ? sortOrder : undefined, offset: undefined });
            }}
          >
            <option value="">Default</option>
            {INVOICE_SORT_FIELDS.map((f) => <option key={f} value={f}>{SORT_LABELS[f]}</option>)}
          </select>
          <Button
            variant="outline"
            disabled={!params.sort_by}
            aria-label={`Sort order: ${sortOrder === "asc" ? "ascending" : "descending"}. Click to reverse.`}
            icon={sortOrder === "asc" ? <ArrowUp className="size-4" aria-hidden="true" /> : <ArrowDown className="size-4" aria-hidden="true" />}
            onClick={() => update({ ...params, sort_order: sortOrder === "asc" ? "desc" : "asc", offset: undefined })}
          >
            {sortOrder === "asc" ? "Asc" : "Desc"}
          </Button>
          <Button variant="outline" aria-expanded={showFilters} icon={<SlidersHorizontal className="size-4" aria-hidden="true" />} onClick={() => setShowFilters((v) => !v)}>
            Filters{chips.length > 0 ? ` (${chips.length})` : ""}
          </Button>
        </div>
      </div>

      {showFilters && <InvoiceFilters applied={pickFilters(params)} onApply={applyFilters} onReset={reset} />}

      {chips.length > 0 && (
        <ul aria-label="Active filters" className="flex flex-wrap items-center gap-2">
          {chips.map((c) => (
            <li key={c.key} className="inline-flex items-center gap-1 rounded-full border border-brand/20 bg-brand-soft py-0.5 pl-3 pr-1 text-xs font-medium text-brand">
              {c.label}
              <button type="button" onClick={c.clear} aria-label={`Remove filter: ${c.label}`} className="rounded-full p-0.5 hover:bg-brand/10"><X className="size-3" aria-hidden="true" /></button>
            </li>
          ))}
          <li><Button variant="ghost" size="sm" onClick={reset}>Reset filters</Button></li>
        </ul>
      )}

      <Card className="overflow-hidden [&>div]:p-0">
        {state.status === "loading" && <div className="p-5"><LoadingState variant="skeleton" label="Loading invoices…" /></div>}
        {state.status === "error" && (
          <div className="p-5"><ApiErrorState error={state.error} title="Couldn't load invoices" onRetry={retry} /></div>
        )}
        {state.status === "success" && state.data.items.length === 0 && (
          <div className="p-5">
            {filtersActive ? (
              <EmptyState icon={Search} title="No invoices match your search or filters" description="Try a different search term or clear some filters." action={<Button variant="outline" onClick={reset}>Reset filters</Button>} />
            ) : (
              <EmptyState icon={FileText} title="No invoices yet" description="Import a CSV file to get started, or load the synthetic demo invoices." action={<Button onClick={() => setImportOpen(true)}>Import CSV</Button>} />
            )}
          </div>
        )}
        {state.status === "success" && state.data.items.length > 0 && (
          <>
            <InvoiceTable invoices={state.data.items} />
            <InvoicePagination
              total={state.data.total}
              limit={state.data.limit}
              offset={state.data.offset}
              onPage={(offset) => update({ ...params, offset: offset || undefined })}
            />
          </>
        )}
      </Card>

      {importOpen && <CsvImportDialog open onClose={() => setImportOpen(false)} onImported={onImported} />}

      <ConfirmDialog
        open={confirmSeed}
        title="Load demo invoices?"
        message="This will add synthetic demonstration invoices to the RecoverAI database. Existing invoices will not be overwritten."
        confirmLabel="Load demo invoices"
        loading={seeding}
        onConfirm={() => void runSeed()}
        onCancel={() => !seeding && setConfirmSeed(false)}
      />
    </PageContainer>
  );
}
