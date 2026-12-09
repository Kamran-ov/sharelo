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

const snapshot = () => media()?.matches ?? false;

export function useIsDesktop(): boolean {
  return useSyncExternalStore(subscribe, snapshot, () => false);
}
