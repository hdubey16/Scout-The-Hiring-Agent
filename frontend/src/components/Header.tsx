import { Compass } from "lucide-react";
import { Link } from "react-router-dom";
import { ThemeToggle } from "../theme/ThemeToggle";

export function Header() {
  return (
    <header role="banner" className="relative z-10 border-b border-border/70 bg-bg/80 backdrop-blur">
      <div className="mx-auto flex h-14 max-w-7xl items-center justify-between px-4 sm:px-6">
        <Link to="/" className="flex items-center gap-2 text-ink" aria-label="Scout home">
          <Compass size={20} className="text-signal" aria-hidden />
          <span className="font-display text-xl tracking-tight">Scout</span>
          <span className="hidden text-xs text-muted sm:inline">talent market briefs</span>
        </Link>
        <nav aria-label="Main" className="flex items-center gap-2">
          <Link
            to="/"
            className="rounded-[10px] px-3 py-1.5 text-sm text-muted hover:bg-surface-2 hover:text-ink"
          >
            New scout
          </Link>
          <ThemeToggle />
        </nav>
      </div>
    </header>
  );
}
