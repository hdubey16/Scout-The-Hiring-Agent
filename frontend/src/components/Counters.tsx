import { animate, useReducedMotion } from "framer-motion";
import { useEffect, useRef } from "react";
import type { Counters as C } from "../api/types";

function TickNumber({ value }: { value: number }) {
  const ref = useRef<HTMLSpanElement>(null);
  const prev = useRef(value);
  const reduce = useReducedMotion();
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    if (reduce) {
      el.textContent = value.toLocaleString("en-US");
      return;
    }
    const controls = animate(prev.current, value, {
      duration: 0.4,
      ease: "easeOut",
      onUpdate: (v) => (el.textContent = Math.round(v).toLocaleString("en-US")),
    });
    prev.current = value;
    return () => controls.stop();
  }, [value, reduce]);
  return <span ref={ref}>{value.toLocaleString("en-US")}</span>;
}

/** Live counters above the graph map, with tick-up animation. */
export function Counters({ counters }: { counters: C }) {
  const items = [
    { label: "Postings fetched", value: counters.fetched },
    { label: "Unique", value: counters.unique },
    { label: "Relevant", value: counters.relevant },
    {
      label: "Batches done",
      value: counters.batches_done,
      suffix: counters.batches_total ? ` / ${counters.batches_total}` : "",
    },
  ];
  return (
    <dl className="grid grid-cols-2 gap-2 sm:grid-cols-4" aria-label="Run counters">
      {items.map((it) => (
        <div key={it.label} className="card px-3 py-2.5">
          <dt className="text-[11px] uppercase tracking-wide text-muted">{it.label}</dt>
          <dd className="num text-xl text-ink">
            <TickNumber value={it.value} />
            {it.suffix && <span className="text-sm text-muted">{it.suffix}</span>}
          </dd>
        </div>
      ))}
    </dl>
  );
}
