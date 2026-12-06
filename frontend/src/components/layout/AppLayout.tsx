import { useEffect, useState } from "react";
import { Outlet, useLocation } from "react-router-dom";
import { DemoProvider } from "../../features/demo/demoStore";
import { Sidebar } from "./Sidebar";
import { Topbar } from "./Topbar";

const COLLAPSE_KEY = "recoverai.ui.sidebarCollapsed";

function readCollapsed(): boolean {
  try { return window.localStorage.getItem(COLLAPSE_KEY) === "1"; } catch { return false; }
}

export function AppLayout() {
  const [menuOpen, setMenuOpen] = useState(false);
  const [collapsed, setCollapsed] = useState(readCollapsed);
  const { pathname } = useLocation();

  useEffect(() => { setMenuOpen(false); }, [pathname]);
  useEffect(() => {
    if (!menuOpen) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setMenuOpen(false);
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [menuOpen]);
  const toggle = () => setCollapsed((c) => {
    try { window.localStorage.setItem(COLLAPSE_KEY, c ? "0" : "1"); } catch { /* storage unavailable: keep in memory */ }
    return !c;
  });

  return (
    <DemoProvider>
      <div className="flex h-full overflow-hidden">
        <Sidebar open={menuOpen} onClose={() => setMenuOpen(false)} collapsed={collapsed} onToggleCollapsed={toggle} />
        <div className="flex min-w-0 flex-1 flex-col">
          <Topbar onMenuClick={() => setMenuOpen(true)} menuOpen={menuOpen} />
          <main id="main" className="min-w-0 flex-1 overflow-y-auto overflow-x-hidden">
            <Outlet />
          </main>
        </div>
      </div>
    </DemoProvider>
  );
}
