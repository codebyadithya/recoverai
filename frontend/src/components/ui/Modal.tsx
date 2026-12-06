import { useEffect, useId, useRef } from "react";
import type { ReactNode } from "react";
import { X } from "lucide-react";
import { useDialogFocus } from "../../hooks/useDialogFocus";
import { cn } from "../../lib/utils";

interface ModalProps {
  title: string;
  description?: ReactNode;
  onClose: () => void;
  children: ReactNode;
  footer?: ReactNode;
  size?: "md" | "lg" | "xl";
  /** Optional element shown before the title (icon / brand tile). */
  leading?: ReactNode;
}

/** Accessible modal dialog: focus trapped, Escape closes, focus returns to the opener. */
export function Modal({ title, description, onClose, children, footer, size = "lg", leading }: ModalProps) {
  const ref = useRef<HTMLDivElement>(null);
  const titleId = useId();
  const descId = useId();
  const closeRef = useRef(onClose);
  closeRef.current = onClose;
  useDialogFocus(true, ref);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && closeRef.current();
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);
  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center bg-ink/45 p-0 backdrop-blur-[2px] sm:items-center sm:p-4">
      <div ref={ref} role="dialog" aria-modal="true" aria-labelledby={titleId} aria-describedby={description ? descId : undefined}
        className={cn("flex max-h-[94dvh] w-full flex-col rounded-t-2xl border border-line bg-card shadow-pop sm:rounded-2xl", size === "md" ? "max-w-lg" : size === "lg" ? "max-w-2xl" : "max-w-4xl")}>
        <div className="flex items-start gap-3 border-b border-line px-5 py-4 sm:px-6">
          {leading}
          <div className="min-w-0 flex-1">
            <h2 id={titleId} className="text-base">{title}</h2>
            {description && <div id={descId} className="mt-0.5 text-sm text-muted">{description}</div>}
          </div>
          <button type="button" onClick={onClose} aria-label="Close dialog" className="-mr-1 rounded-lg p-1.5 text-muted hover:bg-page hover:text-ink"><X className="size-4" aria-hidden="true" /></button>
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto px-5 py-5 sm:px-6">{children}</div>
        {footer && <div className="flex flex-col-reverse gap-2 border-t border-line px-5 py-3.5 sm:flex-row sm:items-center sm:justify-end sm:px-6">{footer}</div>}
      </div>
    </div>
  );
}
