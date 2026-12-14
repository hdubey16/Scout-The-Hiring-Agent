/**
 * Small shared primitives (shadcn-style: plain components styled with tokens).
 * Radix supplies behaviour for the complex ones (menus, dialogs, sliders, tabs).
 */
import * as SliderPrimitive from "@radix-ui/react-slider";
import * as ToggleGroup from "@radix-ui/react-toggle-group";
import { X } from "lucide-react";
import type { ButtonHTMLAttributes, ReactNode } from "react";
import { cn } from "../lib/utils";

type Variant = "primary" | "secondary" | "ghost";

export function Button({
  variant = "secondary",
  size = "md",
  className,
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; size?: "sm" | "md" | "lg" }) {
  return (
    <button
      {...props}
      className={cn(
        "inline-flex items-center justify-center gap-2 rounded-[10px] font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-50",
        size === "sm" && "h-8 px-3 text-sm",
        size === "md" && "h-10 px-4 text-sm",
        size === "lg" && "h-12 px-6 text-base",
        variant === "primary" && "bg-signal text-signal-ink hover:brightness-110",
        variant === "secondary" && "border border-border bg-surface text-ink hover:bg-surface-2",
        variant === "ghost" && "text-muted hover:bg-surface-2 hover:text-ink",
        className,
      )}
    />
  );
}

export function Chip({
  children,
  selected,
  onClick,
  onRemove,
  className,
}: {
  children: ReactNode;
  selected?: boolean;
  onClick?: () => void;
  onRemove?: () => void;
  className?: string;
}) {
  const base = cn(
    "inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-sm transition-colors",
    selected
      ? "border-signal bg-signal text-signal-ink"
      : "border-border bg-surface text-ink hover:bg-surface-2",
    className,
  );
  if (onRemove) {
    return (
      <span className={base}>
        {children}
        <button
          type="button"
          onClick={onRemove}
          aria-label={`Remove ${String(children)}`}
          className="-mr-1 rounded-full p-0.5 hover:bg-surface-2"
        >
          <X size={13} aria-hidden />
        </button>
      </span>
    );
  }
  return (
    <button type="button" onClick={onClick} aria-pressed={selected} className={base}>
      {children}
    </button>
  );
}

export function SectionTitle({ n, children, id }: { n?: number; children: ReactNode; id?: string }) {
  return (
    <h2 id={id} className="mb-4 flex items-baseline gap-3 font-display text-2xl text-ink">
      {n != null && <span className="num text-sm text-signal">{String(n).padStart(2, "0")}</span>}
      {children}
    </h2>
  );
}

export function Label({ htmlFor, children }: { htmlFor: string; children: ReactNode }) {
  return (
    <label htmlFor={htmlFor} className="mb-1.5 block text-xs font-medium uppercase tracking-wide text-muted">
      {children}
    </label>
  );
}

export const inputClass =
  "h-10 w-full rounded-[10px] border border-border bg-surface px-3 text-sm text-ink placeholder:text-muted focus:border-signal focus:outline-none";

export function Skeleton({ className }: { className?: string }) {
  return <div aria-hidden className={cn("animate-pulse rounded-[10px] bg-surface-2", className)} />;
}

export function Switch({
  id,
  checked,
  onChange,
  label,
}: {
  id: string;
  checked: boolean;
  onChange: (v: boolean) => void;
  label: string;
}) {
  return (
    <label htmlFor={id} className="inline-flex cursor-pointer items-center gap-3 text-sm text-ink">
      <button
        id={id}
        type="button"
        role="switch"
        aria-checked={checked}
        onClick={() => onChange(!checked)}
        className={cn(
          "relative inline-flex h-6 w-11 shrink-0 items-center rounded-full border transition-colors",
          checked ? "border-signal bg-signal" : "border-border bg-surface-2",
        )}
      >
        <span
          className={cn(
            // Anchored left (an absolute child of a <button> would otherwise sit centred).
            "absolute left-0.5 h-5 w-5 rounded-full bg-surface shadow transition-transform",
            checked ? "translate-x-5" : "translate-x-0",
          )}
        />
      </button>
      {label}
    </label>
  );
}

export function Segmented<T extends string>({
  value,
  options,
  onChange,
  label,
}: {
  value: T;
  options: { value: T; label: string }[];
  onChange: (v: T) => void;
  label: string;
}) {
  return (
    <ToggleGroup.Root
      type="single"
      value={value}
      onValueChange={(v) => v && onChange(v as T)}
      aria-label={label}
      className="inline-flex rounded-[10px] border border-border bg-surface p-0.5"
    >
      {options.map((o) => (
        <ToggleGroup.Item
          key={o.value}
          value={o.value}
          aria-label={o.label.replace(/d$/, " days")}
          className="whitespace-nowrap rounded-lg px-3 py-1.5 text-sm text-muted data-[state=on]:bg-signal data-[state=on]:text-signal-ink"
        >
          {o.label}
        </ToggleGroup.Item>
      ))}
    </ToggleGroup.Root>
  );
}

export function Slider({
  value,
  min,
  max,
  step,
  onChange,
  label,
}: {
  value: number;
  min: number;
  max: number;
  step: number;
  onChange: (v: number) => void;
  label: string;
}) {
  return (
    <SliderPrimitive.Root
      value={[value]}
      min={min}
      max={max}
      step={step}
      onValueChange={(v) => onChange(v[0] ?? value)}
      className="relative flex h-5 w-full touch-none select-none items-center"
    >
      <SliderPrimitive.Track className="relative h-1.5 grow rounded-full bg-surface-2">
        <SliderPrimitive.Range className="absolute h-full rounded-full bg-signal" />
      </SliderPrimitive.Track>
      <SliderPrimitive.Thumb
        aria-label={label}
        className="block h-5 w-5 rounded-full border-2 border-signal bg-surface"
      />
    </SliderPrimitive.Root>
  );
}
