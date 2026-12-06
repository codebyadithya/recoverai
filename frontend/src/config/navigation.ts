import { Activity, BellRing, BrainCircuit, ClipboardCheck, FileText, Gavel, LayoutDashboard, PhoneCall, Plug, Settings, WalletCards } from "lucide-react";
import type { LucideIcon } from "lucide-react";

export interface NavItem {
  to: string;
  label: string;
  /** Subtitle shown in the top header. */
  description: string;
  icon: LucideIcon;
  /** Marks routes that are frontend demonstration experiences. */
  demo?: boolean;
}

export interface NavSection {
  title: string;
  items: readonly NavItem[];
}

export const NAV_SECTIONS: readonly NavSection[] = [
  {
    title: "Main",
    items: [
      { to: "/", label: "Overview", description: "Receivables command center", icon: LayoutDashboard },
      { to: "/receivables", label: "Receivables", description: "Outstanding balances and exposure", icon: WalletCards },
      { to: "/invoices", label: "Invoices", description: "Track and resolve overdue invoices", icon: FileText },
      { to: "/analysis", label: "Resolution Center", description: "AI blocker analysis with human review", icon: BrainCircuit },
      { to: "/calls", label: "Voice & Calls", description: "Browser voice sessions and outbound calls", icon: PhoneCall },
      { to: "/tasks", label: "Tasks", description: "Approve and track resolution work", icon: ClipboardCheck },
    ],
  },
  {
    title: "Automation",
    items: [
      { to: "/integrations", label: "Integrations", description: "Connect the accounting software you already use", icon: Plug, demo: true },
      { to: "/monitoring", label: "Overdue Monitoring", description: "Ageing, follow-up rules and escalation", icon: BellRing, demo: true },
      { to: "/msme", label: "MSME Samadhaan", description: "Human-approved escalation preparation", icon: Gavel, demo: true },
    ],
  },
  {
    title: "Management",
    items: [
      { to: "/activity", label: "Activity", description: "Invoice audit trail", icon: Activity },
      { to: "/settings", label: "Settings", description: "Workspace and demo preferences", icon: Settings },
    ],
  },
];

export const NAV_ITEMS: readonly NavItem[] = NAV_SECTIONS.flatMap((s) => s.items);

export interface PageMeta {
  section: string | null;
  title: string;
  description: string;
}

export function getPageMeta(pathname: string): PageMeta {
  for (const section of NAV_SECTIONS) {
    const match = section.items.find((i) => i.to === pathname || (i.to !== "/" && pathname.startsWith(`${i.to}/`)));
    if (match) return { section: section.title, title: match.label, description: match.description };
  }
  return { section: null, title: "Page not found", description: "" };
}

export function getPageTitle(pathname: string): string {
  return getPageMeta(pathname).title;
}
