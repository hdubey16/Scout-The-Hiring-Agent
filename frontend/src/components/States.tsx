/** Designed empty, error, setup and loading states (no default spinners). */
import { AlertTriangle, KeyRound, RotateCw, WifiOff } from "lucide-react";
import type { ReactNode } from "react";
import { Button, Skeleton } from "./ui";

function CompassArt({ className }: { className?: string }) {
  return (
    <svg
      viewBox="0 0 120 120"
      className={className}
      aria-hidden
      fill="none"
      stroke="currentColor"
      strokeWidth="1.4"
    >
      <circle cx="60" cy="60" r="46" />
      <circle cx="60" cy="60" r="38" strokeDasharray="2 4" />
      {[0, 90, 180, 270].map((a) => (
        <line key={a} x1="60" y1="10" x2="60" y2="18" transform={`rotate(${a} 60 60)`} />
      ))}
      <path d="M60 26 L67 60 L60 94 L53 60 Z" />
      <path d="M60 26 L67 60 L53 60 Z" fill="currentColor" fillOpacity="0.25" />
      <circle cx="60" cy="60" r="3" fill="currentColor" />
      <text x="60" y="8" textAnchor="middle" fontSize="8" fill="currentColor" stroke="none">
        N
      </text>
    </svg>
  );
}

export function EmptyState({
  title,
  children,
  actions,
}: {
  title: string;
  children: ReactNode;
  actions?: ReactNode;
}) {
  return (
    <div
      className="card mx-auto flex max-w-xl flex-col items-center px-6 py-10 text-center"
      data-testid="empty-state"
    >
      <CompassArt className="mb-4 h-24 w-24 text-teal" />
      <h2 className="font-display text-2xl text-ink">{title}</h2>
      <div className="mt-2 text-sm text-muted">{children}</div>
      {actions && <div className="mt-5 flex flex-wrap justify-center gap-3">{actions}</div>}
    </div>
  );
}

export function ErrorCard({
  title,
  message,
  onRetry,
  offline,
}: {
  title: string;
  message: string;
  onRetry?: () => void;
  offline?: boolean;
}) {
  const Icon = offline ? WifiOff : AlertTriangle;
  return (
    <div role="alert" className="card flex items-start gap-3 border-hard/50 p-4" data-testid="error-card">
      <Icon size={20} className="mt-0.5 shrink-0 text-hard" aria-hidden />
      <div className="flex-1">
        <p className="font-medium text-ink">{title}</p>
        <p className="mt-0.5 text-sm text-muted">{message}</p>
      </div>
      {onRetry && (
        <Button size="sm" onClick={onRetry}>
          <RotateCw size={14} aria-hidden />
          Retry
        </Button>
      )}
    </div>
  );
}

export function SetupNotice({ problems }: { problems: string[] }) {
  return (
    <div className="card mx-auto max-w-2xl p-6" role="alert" data-testid="setup-notice">
      <div className="flex items-start gap-3">
        <KeyRound size={22} className="mt-0.5 text-competitive" aria-hidden />
        <div>
          <h2 className="font-display text-xl text-ink">Scout needs a little setup</h2>
          <p className="mt-1 text-sm text-muted">
            The server is running, but it can't start a scout yet. Add the missing keys to{" "}
            <code className="num">.env</code> (see the README, "Setup") and restart the backend.
          </p>
          <ul className="mt-3 list-disc space-y-1 pl-5 text-sm text-ink">
            {problems.map((p) => (
              <li key={p}>{p}</li>
            ))}
          </ul>
        </div>
      </div>
    </div>
  );
}

export function RunSkeleton() {
  return (
    <div
      className="grid gap-4 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]"
      aria-busy="true"
      aria-label="Loading run"
    >
      <Skeleton className="h-[520px]" />
      <div className="space-y-3">
        <div className="grid grid-cols-4 gap-2">
          {[0, 1, 2, 3].map((i) => (
            <Skeleton key={i} className="h-16" />
          ))}
        </div>
        <Skeleton className="h-[440px]" />
      </div>
    </div>
  );
}

export function BriefSkeleton() {
  return (
    <div className="space-y-4" aria-busy="true" aria-label="Loading brief">
      <Skeleton className="h-4 w-48" />
      <Skeleton className="h-10 w-2/3" />
      <Skeleton className="h-20 w-full" />
      <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
        {[0, 1, 2, 3, 4].map((i) => (
          <Skeleton key={i} className="h-24" />
        ))}
      </div>
      <div className="grid gap-4 md:grid-cols-2">
        <Skeleton className="h-64" />
        <Skeleton className="h-64" />
      </div>
    </div>
  );
}
