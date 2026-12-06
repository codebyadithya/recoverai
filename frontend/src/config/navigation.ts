import { BrainCircuit, ClipboardCheck, FileText, History, LayoutDashboard, PhoneCall } from "lucide-react";
import type { LucideIcon } from "lucide-react";

export interface NavItem {
  to: string;
  label: string;
  description: string;
  icon: LucideIcon;
}

export const NAV_ITEMS: readonly NavItem[] = [
  { to: "/", label: "Overview", description: "Product overview", icon: LayoutDashboard },
  { to: "/invoices", label: "Invoices", description: "Track overdue invoices", icon: FileText },
  { to: "/calls", label: "Voice Operations", description: "Voice follow-up sessions", icon: PhoneCall },
  { to: "/analysis", label: "AI Analysis", description: "Invoice blocker analysis", icon: BrainCircuit },
  { to: "/tasks", label: "Resolution Tasks", description: "Approve and track resolutions", icon: ClipboardCheck },
  { to: "/activity", label: "Activity History", description: "Invoice audit trail", icon: History },
];

export function getPageTitle(pathname: string): string {
  const match = NAV_ITEMS.find((i) => i.to === pathname || (i.to !== "/" && pathname.startsWith(`${i.to}/`)));
  return match?.label ?? "Page not found";
}
