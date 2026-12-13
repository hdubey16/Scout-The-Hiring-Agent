import { motion } from "framer-motion";
import type { OutlookLabel } from "../api/types";
import { cn } from "../lib/utils";

const TONE: Record<OutlookLabel, string> = {
  Favourable: "text-favourable border-favourable",
  Competitive: "text-competitive border-competitive",
  "Hard to fill": "text-hard border-hard",
};

/**
 * The hiring outlook as an ink stamp: rotated, double-ruled, landing with a
 * short "stamp" animation (scale + settle). Under reduced motion it just fades in.
 */
export function OutlookStamp({
  label,
  size = "lg",
  animate = true,
}: {
  label: OutlookLabel;
  size?: "lg" | "sm";
  animate?: boolean;
}) {
  const big = size === "lg";
  return (
    <motion.div
      role="img"
      aria-label={`Hiring outlook: ${label}`}
      data-testid="outlook-stamp"
      data-outlook={label}
      initial={animate ? { scale: 1.6, opacity: 0, rotate: -14 } : false}
      animate={{ scale: 1, opacity: 1, rotate: -6 }}
      transition={{ duration: 0.28, ease: [0.2, 0.9, 0.3, 1.2] }}
      className={cn(
        "inline-flex select-none items-center justify-center border-current font-mono font-bold uppercase",
        TONE[label],
        big
          ? "rounded-lg border-[3px] px-4 py-2 text-xl tracking-[0.18em]"
          : "rounded border-2 px-1.5 py-0.5 text-[10px] tracking-[0.12em]",
      )}
      style={{ boxShadow: big ? "inset 0 0 0 3px var(--surface), inset 0 0 0 4px currentColor" : undefined }}
    >
      {label}
    </motion.div>
  );
}
