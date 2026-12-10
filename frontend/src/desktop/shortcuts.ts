import { useEffect, useRef } from "react";

/** Keyboard shortcuts of the desktop shell (ticket 052, docs/design/desktop.md "Shortcuts"). */
export type Action = "add" | "search" | "help" | "go-expenses" | "go-balances" | "go-insights" | "go-recurring";

export const G_TIMEOUT_MS = 1500;

export const SHORTCUTS: [string, string][] = [
  ["N", "Add expense"],
  ["/", "Search expenses"],
  ["G then E", "Go to Expenses"],
  ["G then B", "Go to Balances"],
  ["G then I", "Go to Insights"],
  ["G then R", "Go to Recurring"],
  ["?", "Show this list"],
  ["Esc", "Close a panel or dialog"],
  ["Ctrl/⌘ + Enter", "Save the expense panel"],
];

const GO: Record<string, Action> = { e: "go-expenses", b: "go-balances", i: "go-insights", r: "go-recurring" };

export interface KeyLike {
  key: string;
  ctrlKey?: boolean;
  metaKey?: boolean;
  altKey?: boolean;
  target?: EventTarget | null;
}

/** True while the person is typing: a shortcut must never eat a typed letter. */
export function isTyping(target: EventTarget | null | undefined): boolean {
  if (!target || typeof (target as Element).closest !== "function") return false;
  const el = target as HTMLElement;
  if (el.isContentEditable) return true;
  return el.closest("input, textarea, select, [contenteditable=''], [contenteditable='true']") !== null;
}

/**
 * The action for one keydown, given when the last bare `G` was pressed (null = none pending).
 * Returns the action (or null) and the new pending `G` time. Pure: no DOM, no clock.
 */
export function shortcutFor(e: KeyLike, gAt: number | null, now: number): { action: Action | null; gAt: number | null } {
  if (e.ctrlKey || e.metaKey || e.altKey || isTyping(e.target)) return { action: null, gAt: null };
  const key = e.key.length === 1 ? e.key.toLowerCase() : e.key;
  if (gAt !== null && now - gAt <= G_TIMEOUT_MS && key in GO) return { action: GO[key], gAt: null };
  if (key === "g") return { action: null, gAt: now };
  if (key === "n") return { action: "add", gAt: null };
  if (key === "/") return { action: "search", gAt: null };
  if (key === "?") return { action: "help", gAt: null };
  return { action: null, gAt: null };
}

/** Mounted by the desktop shell only. `enabled` false while a modal dialog is open. */
export function useShortcuts(onAction: (a: Action) => void, enabled: boolean): void {
  const handler = useRef(onAction);
  handler.current = onAction;
  const on = useRef(enabled);
  on.current = enabled;
  useEffect(() => {
    let gAt: number | null = null;
    const listen = (e: KeyboardEvent) => {
      if (!on.current || e.defaultPrevented) return;
      const next = shortcutFor(e, gAt, Date.now());
      gAt = next.gAt;
      if (next.action) {
        e.preventDefault();
        handler.current(next.action);
      }
    };
    document.addEventListener("keydown", listen);
    return () => document.removeEventListener("keydown", listen);
  }, []);
}
