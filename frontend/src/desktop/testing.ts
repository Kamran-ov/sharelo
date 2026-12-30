import { act } from "@testing-library/react";

import { DESKTOP_QUERY, dropLayoutHolds } from "./useIsDesktop";

type Listener = (e: MediaQueryListEvent) => void;

let width = 390;
const listeners = new Set<Listener>();

function matches(query: string): boolean {
  if (query !== DESKTOP_QUERY) return false;
  return width >= 1024;
}

/** A matchMedia stub driven by a pretend window width; `resetWidth()` removes it (afterEach). */
export function setWidth(next: number): void {
  width = next;
  if (typeof window.matchMedia !== "function" || !(window.matchMedia as unknown as { stub?: boolean }).stub) {
    const fn = (query: string) =>
      ({
        get matches() {
          return matches(query);
        },
        media: query,
        onchange: null,
        addEventListener: (_: string, l: Listener) => listeners.add(l),
        removeEventListener: (_: string, l: Listener) => listeners.delete(l),
        addListener: (l: Listener) => listeners.add(l),
        removeListener: (l: Listener) => listeners.delete(l),
        dispatchEvent: () => true,
      }) as unknown as MediaQueryList;
    Object.assign(fn, { stub: true });
    Object.defineProperty(window, "matchMedia", { configurable: true, writable: true, value: fn });
  }
  act(() => {
    for (const l of [...listeners]) l({ matches: matches(DESKTOP_QUERY), media: DESKTOP_QUERY } as MediaQueryListEvent);
  });
}

export function resetWidth(): void {
  dropLayoutHolds();
  listeners.clear();
  width = 390;
  Object.defineProperty(window, "matchMedia", { configurable: true, writable: true, value: undefined });
}
