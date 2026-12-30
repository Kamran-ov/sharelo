import { useLayoutEffect, useSyncExternalStore } from "react";

/** The one breakpoint (ticket 052, docs/design/desktop.md): desktop from 1024 px, phone below. */
export const DESKTOP_QUERY = "(min-width: 1024px)";

/** The class of a print-only view (`components/ReviewPrint.tsx`, `styles/print.css`). */
export const PRINT_VIEW = "review-print";

function media(): MediaQueryList | null {
  // jsdom and old browsers have no matchMedia: they get the phone layout.
  return typeof window !== "undefined" && typeof window.matchMedia === "function" ? window.matchMedia(DESKTOP_QUERY) : null;
}

// Another layout mounts the page again, which throws away an open panel and what was typed in it (088).
// So the answer stays the same while one of these is held, and the width is read again when the last one is released.
const holds = new Set<object>();
const listeners = new Set<() => void>();

function subscribe(onChange: () => void): () => void {
  const list = media();
  if (!list) return () => {};
  list.addEventListener("change", onChange);
  listeners.add(onChange);
  return () => {
    list.removeEventListener("change", onChange);
    listeners.delete(onChange);
  };
}

let shown = false;
function snapshot(): boolean {
  if (holds.size === 0) shown = media()?.matches ?? false;
  return shown;
}

export function useIsDesktop(): boolean {
  return useSyncExternalStore(subscribe, snapshot, () => false);
}

/**
 * Keeps the layout while the calling component is mounted and `active`. For everything a swap would throw away: panels,
 * sheets, dialogs, a cell being edited, a print view (paper is narrower than 1024 px, 065).
 */
export function useHoldLayout(active = true): void {
  // A layout effect: the hold begins in the commit that shows the panel, before the window can change.
  useLayoutEffect(() => {
    if (!active) return;
    const hold = {};
    holds.add(hold);
    return () => {
      holds.delete(hold);
      // Not at once: when a panel is replaced by another in one commit, the next hold begins right after this.
      queueMicrotask(() => {
        if (holds.size === 0) for (const tell of [...listeners]) tell();
      });
    };
  }, [active]);
}

/** For tests: how many holds there are. */
export const layoutHolds = (): number => holds.size;

/** For tests (`desktop/testing.ts`): a hold left over by one test must not keep the layout of the next. */
export const dropLayoutHolds = (): void => holds.clear();
