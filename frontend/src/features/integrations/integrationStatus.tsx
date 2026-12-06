import type { BadgeVariant } from "../../components/ui/Badge";
import { cn } from "../../lib/utils";
import type { IntegrationDef } from "../demo/demoData";
import type { DemoIntegrationState } from "../demo/demoStore";

export type IntegrationStatusKind = "available" | "demo_connected" | "not_connected" | "coming_soon";

/** "Connected" is reserved for real backend connections; none exist besides CSV upload, which is "Available". */
export function integrationStatus(def: IntegrationDef, state?: DemoIntegrationState): { kind: IntegrationStatusKind; label: string; variant: BadgeVariant } {
  if (def.availability === "live") return { kind: "available", label: "Available", variant: "success" };
  if (def.availability === "coming_soon") return { kind: "coming_soon", label: "Coming soon", variant: "default" };
  if (state?.status === "demo_connected") return { kind: "demo_connected", label: "Demo connection", variant: "info" };
  return { kind: "not_connected", label: "Not connected", variant: "default" };
}

export function IntegrationTile({ def, size = "md" }: { def: IntegrationDef; size?: "sm" | "md" | "lg" }) {
  return (
    <span aria-hidden="true" className={cn("flex shrink-0 items-center justify-center rounded-xl font-bold tracking-tight", size === "sm" ? "size-8 text-[11px]" : size === "md" ? "size-11 text-sm" : "size-14 text-base")}
      style={{ background: def.tile.bg, color: def.tile.fg }}>{def.tile.text}</span>
  );
}
