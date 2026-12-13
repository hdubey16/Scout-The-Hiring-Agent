import { AnimatePresence, motion } from "framer-motion";
import { AlertTriangle, CheckCircle2, CircleDot, MessageSquareReply, PauseCircle, Radio } from "lucide-react";
import { useEffect, useRef } from "react";
import type { LogEntry } from "../api/runReducer";
import { clockTime, cn } from "../lib/utils";

const ICON = {
  step: CheckCircle2,
  progress: CircleDot,
  pause: PauseCircle,
  answer: MessageSquareReply,
  error: AlertTriangle,
  done: Radio,
} as const;

const TONE: Record<LogEntry["kind"], string> = {
  step: "text-teal",
  progress: "text-muted",
  pause: "text-competitive",
  answer: "text-signal",
  error: "text-hard",
  done: "text-favourable",
};

/** Vertical timeline of plain-language events; an aria-live region announces new ones. */
export function MissionLog({ entries, className }: { entries: LogEntry[]; className?: string }) {
  const end = useRef<HTMLLIElement>(null);
  const count = entries.length;
  useEffect(() => {
    if (count > 0) end.current?.scrollIntoView({ block: "nearest" }); // follow new entries
  }, [count]);
  return (
    <section aria-label="Mission log" className={cn("card flex min-h-0 flex-col", className)}>
      <h2 className="border-b border-border px-4 py-3 text-xs font-semibold uppercase tracking-wider text-muted">
        Mission log
      </h2>
      <ol
        aria-live="polite"
        aria-relevant="additions"
        className="min-h-0 flex-1 space-y-0 overflow-y-auto px-4 py-3"
      >
        {entries.length === 0 && (
          <li className="py-2 text-sm text-muted">Waiting for the scout to report in…</li>
        )}
        <AnimatePresence initial={false}>
          {entries.map((e) => {
            const Icon = ICON[e.kind];
            return (
              <motion.li
                key={e.id}
                layout="position"
                initial={{ opacity: 0, y: 6 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ duration: 0.18, ease: "easeOut" }}
                className="relative flex gap-3 border-l border-border pb-3 pl-4 last:pb-0"
              >
                <Icon
                  size={15}
                  aria-hidden
                  className={cn("absolute -left-[8px] top-0.5 bg-surface", TONE[e.kind])}
                />
                <div className="min-w-0 flex-1">
                  <p
                    className={cn("text-sm leading-snug", e.kind === "progress" ? "text-muted" : "text-ink")}
                  >
                    {e.text}
                  </p>
                </div>
                {e.ts && (
                  <time dateTime={e.ts} className="num shrink-0 text-[11px] text-muted">
                    {clockTime(e.ts)}
                  </time>
                )}
              </motion.li>
            );
          })}
        </AnimatePresence>
        <li ref={end} aria-hidden />
      </ol>
    </section>
  );
}
