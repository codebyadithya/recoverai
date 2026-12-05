import { AudioLines, ClipboardCheck, FileText, Info, ShieldCheck, Sparkles } from "lucide-react";
import type { LucideIcon } from "lucide-react";
import type { BadgeVariant } from "../../components/ui/Badge";

export type EventCategory = "invoice" | "voice" | "analysis" | "review" | "task" | "other";

export const CATEGORY: Record<EventCategory, { label: string; icon: LucideIcon; variant: BadgeVariant }> = {
  invoice: { label: "Invoice", icon: FileText, variant: "default" },
  voice: { label: "Voice", icon: AudioLines, variant: "info" },
  analysis: { label: "AI analysis", icon: Sparkles, variant: "info" },
  review: { label: "Review", icon: ShieldCheck, variant: "warning" },
  task: { label: "Task", icon: ClipboardCheck, variant: "success" },
  other: { label: "Event", icon: Info, variant: "default" },
};

/** Readable names for event types the backend is known (or expected) to record. Unknown types fall back to the backend's own title. */
export const EVENT_LABELS: Record<string, string> = {
  INVOICE_IMPORTED: "Invoice imported",
  INVOICE_SEEDED: "Demo invoice loaded",
  TASK_CREATED: "Resolution task created",
  TASK_UPDATED: "Resolution task updated",
  VOICE_SESSION_CREATED: "Voice session created",
  VOICE_SESSION_ENDED: "Voice session ended",
  VOICE_ANALYSIS_COMPLETED: "Voice analysis completed",
  VOICE_ANALYSIS_FAILED: "Voice analysis failed",
  RESOLUTION_APPROVED: "Resolution approved",
  RESOLUTION_REJECTED: "Resolution rejected",
};

export function categoryOf(eventType: string): EventCategory {
  if (eventType.startsWith("INVOICE_")) return "invoice";
  if (eventType.startsWith("VOICE_ANALYSIS_")) return "analysis";
  if (eventType.startsWith("VOICE_")) return "voice";
  if (eventType.startsWith("RESOLUTION_")) return "review";
  if (eventType.startsWith("TASK_")) return "task";
  return "other";
}

export interface EventLink { label: string; to: string }

const str = (v: unknown): string | null => (typeof v === "string" && v.trim() ? v : null);

/** Links only to records whose ids the backend actually put in the event metadata. */
export function eventLinks(meta: Record<string, unknown> | null | undefined): EventLink[] {
  if (!meta) return [];
  const links: EventLink[] = [];
  const session = str(meta.voice_session_id) ?? str(meta.session_id);
  if (session) links.push({ label: "Voice session", to: `/calls/${encodeURIComponent(session)}` });
  const analysis = str(meta.analysis_id);
  if (analysis) links.push({ label: "Analysis", to: `/analysis/${encodeURIComponent(analysis)}` });
  if (str(meta.task_id)) links.push({ label: "Resolution tasks", to: "/tasks" });
  return links;
}
