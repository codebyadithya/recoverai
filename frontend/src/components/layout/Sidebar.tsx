import { NavLink } from "react-router-dom";
import { X } from "lucide-react";
import { NAV_ITEMS } from "../../config/navigation";
import { cn } from "../../lib/utils";

interface SidebarProps {
  open: boolean;
  onClose: () => void;
}

export function Sidebar({ open, onClose }: SidebarProps) {
  return (
    <>
      {open && <div className="fixed inset-0 z-30 bg-ink/40 lg:hidden" onClick={onClose} aria-hidden="true" />}
      <aside
        id="app-sidebar"
        className={cn(
          "fixed inset-y-0 left-0 z-40 flex w-64 flex-col bg-sidebar text-white transition-transform lg:static lg:z-auto lg:w-60 lg:translate-x-0 lg:transition-none",
          open ? "translate-x-0" : "-translate-x-full",
        )}
      >
        <div className="flex h-16 shrink-0 items-center justify-between px-5">
          <div className="flex items-center gap-2.5">
            <span className="flex size-8 items-center justify-center rounded-md bg-brand text-sm font-bold shadow-sm" aria-hidden="true">R</span>
            <span className="text-base font-semibold tracking-tight">RecoverAI</span>
          </div>
          <button type="button" onClick={onClose} aria-label="Close navigation menu" className="rounded p-2 text-white/70 hover:bg-white/10 hover:text-white lg:hidden">
            <X className="size-5" aria-hidden="true" />
          </button>
        </div>

        <nav aria-label="Primary" className="flex-1 overflow-y-auto px-3 py-2">
          <ul className="space-y-1">
            {NAV_ITEMS.map(({ to, label, icon: Icon }) => (
              <li key={to}>
                <NavLink
                  to={to}
                  end={to === "/"}
                  onClick={onClose}
                  className={({ isActive }) =>
                    cn(
                      "flex min-h-10 items-center gap-3 rounded-md border-l-2 px-3 py-2 text-sm font-medium transition-colors",
                      isActive ? "border-brand-hover bg-sidebar-hover text-white shadow-[inset_2px_0_0_0_#6f8cf0]" : "border-transparent text-white/65 hover:bg-sidebar-hover/60 hover:text-white",
                    )
                  }
                >
                  <Icon className="size-[18px] shrink-0" aria-hidden="true" />
                  <span>{label}</span>
                </NavLink>
              </li>
            ))}
          </ul>
        </nav>

        <div className="shrink-0 border-t border-white/10 px-5 py-4">
          <p className="text-sm font-medium">RecoverAI</p>
          <p className="mt-0.5 text-xs text-white/55">AI-powered invoice resolution</p>
        </div>
      </aside>
    </>
  );
}
