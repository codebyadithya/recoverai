import { NavLink } from "react-router-dom";
import { ChevronsLeft, ChevronsRight, X } from "lucide-react";
import { NAV_SECTIONS } from "../../config/navigation";
import { cn } from "../../lib/utils";
import { SidebarBrand } from "../brand/BrandLogo";

interface SidebarProps {
  open: boolean;
  onClose: () => void;
  collapsed: boolean;
  onToggleCollapsed: () => void;
}

export function Sidebar({ open, onClose, collapsed, onToggleCollapsed }: SidebarProps) {
  return (
    <>
      {open && <div className="fixed inset-0 z-30 bg-ink/50 lg:hidden" onClick={onClose} aria-hidden="true" />}
      <aside
        id="app-sidebar"
        className={cn(
          "fixed inset-y-0 left-0 z-40 flex w-64 flex-col bg-sidebar text-white transition-transform lg:static lg:z-auto lg:translate-x-0 lg:transition-[width]",
          collapsed ? "lg:w-[76px]" : "lg:w-64",
          open ? "translate-x-0" : "-translate-x-full",
        )}
      >
        <div className={cn("flex h-16 shrink-0 items-center justify-between", collapsed ? "px-5 lg:justify-center lg:px-0" : "px-5")}>
          <SidebarBrand collapsed={collapsed} />
          <button type="button" onClick={onClose} aria-label="Close navigation menu" className="rounded-lg p-2 text-white/70 hover:bg-white/10 hover:text-white lg:hidden">
            <X className="size-5" aria-hidden="true" />
          </button>
        </div>

        <nav aria-label="Primary" className="no-scrollbar min-h-0 flex-1 overflow-y-auto overflow-x-hidden px-3 pb-2 pt-1">
          {NAV_SECTIONS.map((section) => (
            <div key={section.title} className="mt-3 first:mt-0">
              <p className={cn("px-3 pb-1.5 text-[11px] font-semibold uppercase tracking-[0.08em] text-white/40", collapsed && "lg:sr-only")}>{section.title}</p>
              <ul className="space-y-0.5">
                {section.items.map(({ to, label, icon: Icon, demo }) => (
                  <li key={to}>
                    <NavLink
                      to={to}
                      end={to === "/"}
                      onClick={onClose}
                      title={collapsed ? label : undefined}
                      className={({ isActive }) =>
                        cn(
                          "group relative flex min-h-9 items-center gap-3 rounded-[10px] px-3 py-1.5 text-[13.5px] font-medium transition-colors",
                          collapsed && "lg:justify-center lg:px-0",
                          isActive ? "bg-brand text-white shadow-[0_6px_16px_-8px_rgb(47_91_234/0.9)]" : "text-white/65 hover:bg-sidebar-hover hover:text-white",
                        )
                      }
                    >
                      <Icon className="size-[18px] shrink-0" aria-hidden="true" />
                      <span className={cn("truncate", collapsed && "lg:sr-only")}>{label}</span>
                      {demo && !collapsed && <span aria-hidden="true" className="ml-auto rounded bg-white/10 px-1.5 py-px text-[10px] font-semibold uppercase tracking-wide text-white/55">Demo</span>}
                    </NavLink>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </nav>

        <div className="shrink-0 border-t border-sidebar-line p-3">
          <div className={cn("flex items-center gap-3 rounded-[10px] px-2 py-2", collapsed && "lg:justify-center lg:px-0")}>
            <span className="flex size-9 shrink-0 items-center justify-center rounded-full bg-accent/20 text-sm font-semibold text-[#5fe0d8]" aria-hidden="true">FO</span>
            <div className={cn("min-w-0", collapsed && "lg:sr-only")}>
              <p className="truncate text-sm font-medium">Finance Operations</p>
              <p className="truncate text-xs text-white/50">Receivables team</p>
            </div>
          </div>
          <button type="button" onClick={onToggleCollapsed} aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"} aria-pressed={collapsed}
            className={cn("mt-1 hidden w-full items-center gap-2 rounded-[10px] px-3 py-2 text-xs font-medium text-white/55 hover:bg-sidebar-hover hover:text-white lg:flex", collapsed && "justify-center px-0")}>
            {collapsed ? <ChevronsRight className="size-4" aria-hidden="true" /> : <><ChevronsLeft className="size-4" aria-hidden="true" />Collapse</>}
          </button>
        </div>
      </aside>
    </>
  );
}
