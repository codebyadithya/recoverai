import { Menu } from "lucide-react";
import { useLocation } from "react-router-dom";
import { getPageTitle } from "../../config/navigation";
import { BackendStatus } from "../shared/BackendStatus";

export function Topbar({ onMenuClick, menuOpen }: { onMenuClick: () => void; menuOpen: boolean }) {
  const { pathname } = useLocation();
  return (
    <header className="sticky top-0 z-20 flex h-16 shrink-0 items-center justify-between gap-4 border-b border-line bg-card px-4 sm:px-6 lg:px-8">
      <div className="flex min-w-0 items-center gap-3">
        <button
          type="button"
          onClick={onMenuClick}
          aria-label="Open navigation menu"
          aria-expanded={menuOpen}
          aria-controls="app-sidebar"
          className="-ml-2 flex size-10 items-center justify-center rounded-md text-muted hover:bg-page hover:text-ink lg:hidden"
        >
          <Menu className="size-5" aria-hidden="true" />
        </button>
        <nav aria-label="Breadcrumb" className="min-w-0 truncate text-sm">
          <span className="text-muted">RecoverAI</span>
          <span className="mx-2 text-line" aria-hidden="true">/</span>
          <span className="font-medium" aria-current="page">{getPageTitle(pathname)}</span>
        </nav>
      </div>
      <BackendStatus />
    </header>
  );
}
