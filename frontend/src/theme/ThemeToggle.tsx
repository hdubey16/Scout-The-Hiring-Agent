import * as Menu from "@radix-ui/react-dropdown-menu";
import { AnimatePresence, motion } from "framer-motion";
import { Check, Monitor, Moon, Sun } from "lucide-react";
import { useTheme } from "./ThemeProvider";
import type { ThemeMode } from "./theme";

const OPTIONS: { mode: ThemeMode; label: string; Icon: typeof Sun }[] = [
  { mode: "system", label: "System", Icon: Monitor },
  { mode: "light", label: "Light", Icon: Sun },
  { mode: "dark", label: "Dark", Icon: Moon },
];

/** Header control: animated sun/moon button that opens a 3-option menu. */
export function ThemeToggle() {
  const { mode, resolved, setMode } = useTheme();
  const Icon = resolved === "dark" ? Moon : Sun;
  return (
    <Menu.Root>
      <Menu.Trigger
        className="inline-flex h-9 w-9 items-center justify-center rounded-[10px] border border-border bg-surface text-ink hover:bg-surface-2"
        aria-label={`Theme: ${OPTIONS.find((o) => o.mode === mode)?.label}. Change theme`}
      >
        <AnimatePresence mode="wait" initial={false}>
          <motion.span
            key={resolved}
            initial={{ rotate: -90, opacity: 0, scale: 0.6 }}
            animate={{ rotate: 0, opacity: 1, scale: 1 }}
            exit={{ rotate: 90, opacity: 0, scale: 0.6 }}
            transition={{ duration: 0.2, ease: "easeOut" }}
            className="inline-flex"
          >
            <Icon size={17} aria-hidden />
          </motion.span>
        </AnimatePresence>
      </Menu.Trigger>
      <Menu.Portal>
        <Menu.Content
          align="end"
          sideOffset={6}
          className="z-50 min-w-36 rounded-xl border border-border bg-surface p-1 text-sm text-ink shadow-card"
        >
          {OPTIONS.map(({ mode: m, label, Icon: I }) => (
            <Menu.Item
              key={m}
              onSelect={() => setMode(m)}
              className="flex cursor-pointer items-center gap-2 rounded-lg px-2.5 py-1.5 outline-none data-[highlighted]:bg-surface-2"
            >
              <I size={15} aria-hidden />
              <span className="flex-1">{label}</span>
              {mode === m && <Check size={14} aria-label="selected" className="text-signal" />}
            </Menu.Item>
          ))}
        </Menu.Content>
      </Menu.Portal>
    </Menu.Root>
  );
}
