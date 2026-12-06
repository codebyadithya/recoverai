import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import type { ReactNode } from "react";
import { MSME_CHECKLIST, MSME_DEMO_CASES } from "./demoData";
import type { ChecklistId, ChecklistValue, IntegrationId } from "./demoData";

/**
 * Browser-local state for the frontend demonstration workflows (integration wizard, monitoring rules,
 * MSME review). It never leaves this browser and is never sent to the backend.
 */
export type MsmeStatus = "POTENTIAL_CANDIDATE" | "ELIGIBILITY_REVIEW" | "AWAITING_APPROVAL" | "DRAFT_READY";

export interface DemoIntegrationState { status: "demo_connected" | "not_connected"; orgName?: string; connectedAt?: string; lastSync?: string }
export interface MonitoringRules { monitorAfterDays: number; reminderAfterDays: number; escalateAfterDays: number; msmeReviewAfterDays: number; autoReminders: boolean }
export interface MsmeCaseState { status: MsmeStatus; checklist: Record<ChecklistId, ChecklistValue>; notes: string; approvedBy?: string; approvedAt?: string }

interface PersistedDemo {
  integrations: Partial<Record<IntegrationId, DemoIntegrationState>>;
  rules: MonitoringRules;
  msme: Record<string, MsmeCaseState>;
  readNotifications: string[];
}

export const DEFAULT_RULES: MonitoringRules = { monitorAfterDays: 0, reminderAfterDays: 3, escalateAfterDays: 30, msmeReviewAfterDays: 60, autoReminders: true };

function initialMsme(): Record<string, MsmeCaseState> {
  const out: Record<string, MsmeCaseState> = {};
  for (const c of MSME_DEMO_CASES) {
    const checklist = Object.fromEntries(MSME_CHECKLIST.map((i) => [i.id, c.prefill[i.id] ?? "unreviewed"])) as Record<ChecklistId, ChecklistValue>;
    out[c.id] = { status: "POTENTIAL_CANDIDATE", checklist, notes: "" };
  }
  return out;
}

const fresh = (): PersistedDemo => ({ integrations: {}, rules: { ...DEFAULT_RULES }, msme: initialMsme(), readNotifications: [] });
const KEY = "recoverai.demo.v1";
const CHECK_VALUES: readonly ChecklistValue[] = ["unreviewed", "verified", "missing", "manual"];
const STATUSES: readonly MsmeStatus[] = ["POTENTIAL_CANDIDATE", "ELIGIBILITY_REVIEW", "AWAITING_APPROVAL", "DRAFT_READY"];
const intIn = (v: unknown, lo: number, hi: number, d: number) => (typeof v === "number" && Number.isInteger(v) && v >= lo && v <= hi ? v : d);

/** Stored data is untrusted: every field is validated and anything odd falls back to the default. */
function load(): PersistedDemo {
  const base = fresh();
  try {
    const raw = window.localStorage.getItem(KEY);
    if (!raw) return base;
    const p = JSON.parse(raw) as Partial<PersistedDemo>;
    if (p.integrations && typeof p.integrations === "object") {
      for (const [id, v] of Object.entries(p.integrations)) {
        if (id === "zoho-books" && v && (v.status === "demo_connected" || v.status === "not_connected")) {
          base.integrations[id] = { status: v.status, orgName: typeof v.orgName === "string" ? v.orgName : undefined, connectedAt: typeof v.connectedAt === "string" ? v.connectedAt : undefined, lastSync: typeof v.lastSync === "string" ? v.lastSync : undefined };
        }
      }
    }
    const r = (p.rules ?? {}) as Partial<MonitoringRules>;
    base.rules = { monitorAfterDays: intIn(r.monitorAfterDays, 0, 30, DEFAULT_RULES.monitorAfterDays), reminderAfterDays: intIn(r.reminderAfterDays, 1, 60, DEFAULT_RULES.reminderAfterDays), escalateAfterDays: intIn(r.escalateAfterDays, 1, 180, DEFAULT_RULES.escalateAfterDays), msmeReviewAfterDays: intIn(r.msmeReviewAfterDays, 1, 365, DEFAULT_RULES.msmeReviewAfterDays), autoReminders: typeof r.autoReminders === "boolean" ? r.autoReminders : true };
    for (const [id, c] of Object.entries(p.msme ?? {})) {
      if (!base.msme[id] || !c || !STATUSES.includes(c.status)) continue;
      const checklist = { ...base.msme[id]!.checklist };
      for (const item of MSME_CHECKLIST) { const v = c.checklist?.[item.id]; if (CHECK_VALUES.includes(v)) checklist[item.id] = v; }
      base.msme[id] = { status: c.status, checklist, notes: typeof c.notes === "string" ? c.notes.slice(0, 2000) : "", approvedBy: typeof c.approvedBy === "string" ? c.approvedBy.slice(0, 120) : undefined, approvedAt: typeof c.approvedAt === "string" ? c.approvedAt : undefined };
    }
    if (Array.isArray(p.readNotifications)) base.readNotifications = p.readNotifications.filter((x): x is string => typeof x === "string").slice(0, 50);
  } catch { /* corrupt or unavailable storage: start fresh */ }
  return base;
}

export interface DemoNotification { id: string; title: string; detail: string; to: string; read: boolean }

interface DemoContextValue extends PersistedDemo {
  connectIntegration: (id: IntegrationId, orgName: string) => void;
  disconnectIntegration: (id: IntegrationId) => void;
  setRules: (rules: MonitoringRules) => void;
  updateCase: (id: string, patch: Partial<MsmeCaseState>) => void;
  resetDemo: () => void;
  notifications: DemoNotification[];
  markNotificationsRead: () => void;
}

const DemoContext = createContext<DemoContextValue | null>(null);

export function DemoProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<PersistedDemo>(load);
  useEffect(() => {
    try { window.localStorage.setItem(KEY, JSON.stringify(state)); } catch { /* ignore */ }
  }, [state]);

  const connectIntegration = useCallback((id: IntegrationId, orgName: string) => {
    const now = new Date().toISOString();
    setState((s) => ({ ...s, integrations: { ...s.integrations, [id]: { status: "demo_connected", orgName, connectedAt: now, lastSync: now } } }));
  }, []);
  const disconnectIntegration = useCallback((id: IntegrationId) => setState((s) => ({ ...s, integrations: { ...s.integrations, [id]: { status: "not_connected" } } })), []);
  const setRules = useCallback((rules: MonitoringRules) => setState((s) => ({ ...s, rules })), []);
  const updateCase = useCallback((id: string, patch: Partial<MsmeCaseState>) => setState((s) => (s.msme[id] ? { ...s, msme: { ...s.msme, [id]: { ...s.msme[id]!, ...patch } } } : s)), []);
  const resetDemo = useCallback(() => setState(fresh()), []);

  const notifications = useMemo<DemoNotification[]>(() => {
    const list: Omit<DemoNotification, "read">[] = [];
    const zoho = state.integrations["zoho-books"];
    if (zoho?.status === "demo_connected") list.push({ id: "zoho-ready", title: "Zoho Books demo connection ready", detail: `${zoho.orgName ?? "Sample organisation"} · sample data only`, to: "/integrations" });
    else list.push({ id: "connect-accounting", title: "Connect your accounting software", detail: "Try the Zoho Books connection walkthrough.", to: "/integrations" });
    const awaiting = Object.values(state.msme).filter((c) => c.status === "AWAITING_APPROVAL").length;
    const potential = MSME_DEMO_CASES.filter((c) => c.daysOverdue >= state.rules.msmeReviewAfterDays && state.msme[c.id]?.status === "POTENTIAL_CANDIDATE").length;
    if (awaiting) list.push({ id: `msme-await-${awaiting}`, title: `${awaiting} MSME demo case${awaiting > 1 ? "s" : ""} awaiting approval`, detail: "Human approval is required before any package is prepared.", to: "/msme" });
    if (potential) list.push({ id: `msme-pot-${potential}`, title: `${potential} long-overdue demo case${potential > 1 ? "s" : ""} to review`, detail: `Past your ${state.rules.msmeReviewAfterDays}-day internal review threshold.`, to: "/msme" });
    list.push({ id: "monitoring-rules", title: "Review overdue follow-up rules", detail: `Reminder after ${state.rules.reminderAfterDays} days · escalation after ${state.rules.escalateAfterDays} days`, to: "/monitoring" });
    return list.map((n) => ({ ...n, read: state.readNotifications.includes(n.id) }));
  }, [state]);
  const markNotificationsRead = useCallback(() => setState((s) => ({ ...s, readNotifications: [...new Set([...s.readNotifications, ...notifications.map((n) => n.id)])].slice(-50) })), [notifications]);

  const value = useMemo(() => ({ ...state, connectIntegration, disconnectIntegration, setRules, updateCase, resetDemo, notifications, markNotificationsRead }),
    [state, connectIntegration, disconnectIntegration, setRules, updateCase, resetDemo, notifications, markNotificationsRead]);
  return <DemoContext.Provider value={value}>{children}</DemoContext.Provider>;
}

export function useDemo(): DemoContextValue {
  const ctx = useContext(DemoContext);
  if (!ctx) throw new Error("useDemo must be used inside DemoProvider");
  return ctx;
}
