import { useSyncExternalStore } from "react";

/** The one breakpoint (ticket 052, docs/design/desktop.md): desktop from 1024 px, phone below. */
export const DESKTOP_QUERY = "(min-width: 1024px)";

function media(): MediaQueryList | null {
  // jsdom and old browsers have no matchMedia: they get the phone layout.
  return typeof window !== "undefined" && typeof window.matchMedia === "function" ? window.matchMedia(DESKTOP_QUERY) : null;
}

function subscribe(onChange: () => void): () => void {
  const list = media();
  if (!list) return () => {};
  list.addEventListener("change", onChange);
  return () => list.removeEventListener("change", onChange);
}

/** The class of a print-only view (`components/ReviewPrint.tsx`, `styles/print.css`). */
export const PRINT_VIEW = "review-print";

let shown = false;
/** Paper is narrower than 1024 px, so printing from a desktop fires this query. Following it would
 *  swap the page for the phone's and unmount the print view, and the app itself, with every amount
 *  the person chose to hide, would be printed instead (065). */
function snapshot(): boolean {
  if (document.querySelector(`.${PRINT_VIEW}`)) return shown;
  shown = media()?.matches ?? false;
  return shown;
}

export function useIsDesktop(): boolean {
  return useSyncExternalStore(subscribe, snapshot, () => false);
}

/** 088: does nothing yet; the tests are written first. */
export function useHoldLayout(_active = true): void {}
export const layoutHolds = (): number => 0;
