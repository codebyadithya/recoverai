import { useEffect, useId, useRef, useState } from "react";
import type { DragEvent } from "react";
import { Download, FileUp, X } from "lucide-react";
import { useDialogFocus } from "../../hooks/useDialogFocus";
import { Button } from "../../components/ui/Button";
import { importInvoices } from "../../lib/api";
import { toApiError } from "../../lib/api-error";
import { cn } from "../../lib/utils";
import type { ImportResponse } from "../../types/import";
import { CsvImportResults } from "./CsvImportResults";
import { CSV_OPTIONAL_COLUMNS, CSV_REQUIRED_COLUMNS, checkCsvFile, downloadCsvTemplate } from "./csvTemplate";

interface Props {
  open: boolean;
  onClose: () => void;
  /** Called only after the backend has confirmed the import. */
  onImported: (result: ImportResponse) => void;
}

type Phase = "idle" | "uploading" | "done";

export function CsvImportDialog({ open, onClose, onImported }: Props) {
  const titleId = useId();
  const inputRef = useRef<HTMLInputElement>(null);
  const dialogRef = useRef<HTMLDivElement>(null);
  const abortRef = useRef<AbortController | null>(null);
  const busyRef = useRef(false);
  const [file, setFile] = useState<File | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [phase, setPhase] = useState<Phase>("idle");
  const [result, setResult] = useState<ImportResponse | null>(null);
  const [dragging, setDragging] = useState(false);

  const uploading = phase === "uploading";
  useDialogFocus(open, dialogRef);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && !busyRef.current && onClose();
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  useEffect(() => () => abortRef.current?.abort(), []);

  if (!open) return null;

  const choose = (f: File | null) => {
    setResult(null);
    setPhase("idle");
    const check = checkCsvFile(f);
    if (f && !check.ok) {
      setFile(null);
      setProblem(check.message);
    } else {
      setFile(f);
      setProblem(null);
    }
  };

  const onDrop = (e: DragEvent) => {
    e.preventDefault();
    setDragging(false);
    if (!uploading) choose(e.dataTransfer.files[0] ?? null);
  };

  const upload = async () => {
    if (busyRef.current) return; // guards against double-clicks before state re-renders
    const check = checkCsvFile(file);
    if (!check.ok || !file) {
      setProblem(check.ok ? "Choose a CSV file to import." : check.message);
      return;
    }
    busyRef.current = true;
    setPhase("uploading");
    setProblem(null);
    const controller = new AbortController();
    abortRef.current = controller;
    try {
      const response = await importInvoices(file, { signal: controller.signal });
      setResult(response);
      setPhase("done");
      onImported(response);
    } catch (e) {
      const err = toApiError(e);
      if (err.kind !== "aborted") {
        // File-level failure: the whole file was refused. Nothing is reported as imported.
        const fromServer = err.kind === "http" && err.status !== null && err.status < 500 ? err.detail : null;
        setProblem(`The file could not be imported. ${fromServer ?? err.userMessage}`);
      }
      setPhase("idle");
    } finally {
      busyRef.current = false;
      abortRef.current = null;
    }
  };

  const reset = () => {
    setFile(null);
    setResult(null);
    setProblem(null);
    setPhase("idle");
    if (inputRef.current) inputRef.current.value = "";
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-ink/40 p-4">
      <div ref={dialogRef} role="dialog" aria-modal="true" aria-labelledby={titleId} className="flex max-h-[92vh] w-full max-w-3xl flex-col rounded-[var(--radius-card)] border border-line bg-card shadow-pop">
        <header className="flex items-start justify-between gap-4 border-b border-line px-6 py-4">
          <div>
            <h2 id={titleId}>Import invoices from CSV</h2>
            <p className="mt-0.5 text-sm text-muted">Existing invoices are never overwritten.</p>
          </div>
          <button type="button" onClick={onClose} disabled={uploading} aria-label="Close import dialog" className="rounded p-1 text-muted hover:bg-page hover:text-ink disabled:opacity-40">
            <X className="size-5" aria-hidden="true" />
          </button>
        </header>

        <div className="space-y-5 overflow-y-auto px-6 py-5">
          {phase === "done" && result ? (
            <CsvImportResults result={result} />
          ) : (
            <>
              <div
                onDragOver={(e) => { e.preventDefault(); if (!uploading) setDragging(true); }}
                onDragLeave={() => setDragging(false)}
                onDrop={onDrop}
                className={cn("flex flex-col items-center rounded-lg border-2 border-dashed px-6 py-8 text-center", dragging ? "border-brand bg-brand-soft" : "border-line bg-page/50")}
              >
                <FileUp className="size-8 text-brand" aria-hidden="true" />
                <p className="mt-2 text-sm font-medium">Drag and drop a CSV file here</p>
                <p className="text-xs text-muted">.csv files only · maximum 5 MB</p>
                <input ref={inputRef} id={`${titleId}-file`} type="file" accept=".csv,text/csv" className="sr-only" disabled={uploading} onChange={(e) => choose(e.target.files?.[0] ?? null)} />
                <label htmlFor={`${titleId}-file`} className={cn("mt-4 inline-flex h-9 cursor-pointer items-center rounded-md border border-line bg-card px-4 text-sm font-medium hover:bg-page focus-within:outline-2", uploading && "pointer-events-none opacity-50")}>
                  Choose file
                </label>
                {file && <p className="mt-3 break-all text-sm" data-testid="selected-file">Selected: <span className="font-medium">{file.name}</span> ({(file.size / 1024).toFixed(1)} KB)</p>}
              </div>

              {problem && <p role="alert" className="rounded-md border border-danger/20 bg-danger-soft px-3 py-2 text-sm text-danger">{problem}</p>}
              {uploading && <p role="status" className="text-sm text-muted">Uploading and validating your file… please keep this window open.</p>}

              <div className="rounded-md border border-line p-4 text-sm">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h3>Expected columns</h3>
                  <Button variant="ghost" size="sm" icon={<Download className="size-3.5" aria-hidden="true" />} onClick={downloadCsvTemplate}>Download template</Button>
                </div>
                <p className="mt-2 text-muted"><span className="font-medium text-ink">Required:</span> {CSV_REQUIRED_COLUMNS.join(", ")}</p>
                <p className="mt-1 text-muted"><span className="font-medium text-ink">Optional:</span> {CSV_OPTIONAL_COLUMNS.join(", ")}</p>
                <p className="mt-1 text-xs text-muted">Amounts are in rupees (e.g. 125000.00). Dates use YYYY-MM-DD.</p>
              </div>
            </>
          )}
        </div>

        <footer className="flex justify-end gap-3 border-t border-line px-6 py-4">
          {phase === "done" ? (
            <>
              <Button variant="outline" onClick={reset}>Import another file</Button>
              <Button onClick={onClose}>Close</Button>
            </>
          ) : (
            <>
              <Button variant="outline" onClick={onClose} disabled={uploading}>Cancel</Button>
              <Button onClick={() => void upload()} loading={uploading} disabled={!file}>Upload and import</Button>
            </>
          )}
        </footer>
      </div>
    </div>
  );
}
