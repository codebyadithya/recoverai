import { useEffect, useRef, useState } from "react";
import { Bell, ChevronDown, Menu, Settings, Activity, Plug } from "lucide-react";
import { Link, useLocation } from "react-router-dom";
import { getPageMeta } from "../../config/navigation";
import { useDemo } from "../../features/demo/demoStore";
import { BackendStatus } from "../shared/BackendStatus";
import { cn } from "../../lib/utils";

function usePopover() {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => { if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false); };
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => { document.removeEventListener("mousedown", onDown); document.removeEventListener("keydown", onKey); };
  }, [open]);
  return { open, setOpen, ref };
}

const menuItem = "flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-left text-sm hover:bg-page";

export function Topbar({ onMenuClick, menuOpen }: { onMenuClick: () => void; menuOpen: boolean }) {
  const { pathname } = useLocation();
  const meta = getPageMeta(pathname);
  const notes = usePopover();
  const profile = usePopover();
  const { notifications, markNotificationsRead } = useDemo();
  const unread = notifications.filter((n) => !n.read).length;

  useEffect(() => { notes.setOpen(false); profile.setOpen(false); }, [pathname]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <header className="sticky top-0 z-20 flex h-16 shrink-0 items-center justify-between gap-4 border-b border-line bg-card/95 px-4 backdrop-blur sm:px-6 lg:px-8">
      <div className="flex min-w-0 items-center gap-3">
        <button type="button" onClick={onMenuClick} aria-label="Open navigation menu" aria-expanded={menuOpen} aria-controls="app-sidebar"
          className="-ml-2 flex size-10 items-center justify-center rounded-lg text-muted hover:bg-page hover:text-ink lg:hidden">
          <Menu className="size-5" aria-hidden="true" />
        </button>
        <div className="min-w-0">
          <nav aria-label="Breadcrumb" className="truncate text-xs text-muted">
            <span>RecoverAI</span>
            {meta.section && <><span className="mx-1.5 text-line" aria-hidden="true">/</span><span>{meta.section}</span></>}
            <span className="mx-1.5 text-line" aria-hidden="true">/</span>
            <span className="font-medium text-ink" aria-current="page">{meta.title}</span>
          </nav>
          {meta.description && <p className="hidden truncate text-[13px] text-muted sm:block">{meta.description}</p>}
        </div>
      </div>

      <div className="flex shrink-0 items-center gap-2 sm:gap-3">
        <div className="hidden md:block"><BackendStatus compact /></div>
        <div ref={notes.ref} className="relative">
          <button type="button" aria-label={`Notifications${unread ? ` (${unread} unread)` : ""}`} aria-expanded={notes.open} aria-haspopup="true"
            onClick={() => { notes.setOpen(!notes.open); profile.setOpen(false); }}
            className="relative flex size-10 items-center justify-center rounded-full border border-line bg-card text-muted hover:text-ink">
            <Bell className="size-[18px]" aria-hidden="true" />
            {unread > 0 && <span className="absolute right-2 top-2 size-2 rounded-full bg-danger ring-2 ring-card" aria-hidden="true" />}
          </button>
          {notes.open && (
            <div className="absolute right-0 top-12 w-[min(22rem,calc(100vw-2rem))] rounded-2xl border border-line bg-card p-2 shadow-pop">
              <div className="flex items-center justify-between px-2.5 py-1.5">
                <p className="text-sm font-semibold">Notifications</p>
                {unread > 0 && <button type="button" onClick={markNotificationsRead} className="text-xs font-medium text-brand hover:underline">Mark all read</button>}
              </div>
              <ul className="max-h-80 overflow-y-auto">
                {notifications.map((n) => (
                  <li key={n.id}>
                    <Link to={n.to} onClick={() => notes.setOpen(false)} className="flex gap-2.5 rounded-lg px-2.5 py-2 hover:bg-page">
                      <span className={cn("mt-1.5 size-2 shrink-0 rounded-full", n.read ? "bg-line" : "bg-brand")} aria-hidden="true" />
                      <span className="min-w-0"><span className="block text-sm font-medium">{n.title}</span><span className="block text-xs text-muted">{n.detail}</span></span>
                    </Link>
                  </li>
                ))}
              </ul>
              <p className="px-2.5 pb-1.5 pt-1 text-[11px] text-muted">Workspace reminders from this browser’s demo workflows.</p>
            </div>
          )}
        </div>
        <div ref={profile.ref} className="relative">
          <button type="button" aria-label="Open profile menu" aria-expanded={profile.open} aria-haspopup="true"
            onClick={() => { profile.setOpen(!profile.open); notes.setOpen(false); }}
            className="flex items-center gap-2 rounded-full border border-line bg-card py-1 pl-1 pr-2.5 hover:bg-page">
            <span className="flex size-8 items-center justify-center rounded-full bg-sidebar text-xs font-semibold text-white" aria-hidden="true">FO</span>
            <span className="hidden text-left sm:block"><span className="block text-[13px] font-medium leading-tight">Finance Ops</span><span className="block text-[11px] leading-tight text-muted">Admin</span></span>
            <ChevronDown className="size-4 text-muted" aria-hidden="true" />
          </button>
          {profile.open && (
            <div className="absolute right-0 top-12 w-60 rounded-2xl border border-line bg-card p-2 shadow-pop">
              <div className="border-b border-line px-2.5 pb-2 pt-1"><p className="text-sm font-medium">Finance Operations</p><p className="text-xs text-muted">Local workspace · no sign-in configured</p></div>
              <div className="pt-1.5">
                <Link to="/settings" className={menuItem}><Settings className="size-4 text-muted" aria-hidden="true" />Settings</Link>
                <Link to="/integrations" className={menuItem}><Plug className="size-4 text-muted" aria-hidden="true" />Integrations</Link>
                <Link to="/activity" className={menuItem}><Activity className="size-4 text-muted" aria-hidden="true" />Activity</Link>
              </div>
            </div>
          )}
        </div>
      </div>
    </header>
  );
}
