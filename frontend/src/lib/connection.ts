import { useSyncExternalStore } from "react";

/**
 * Whether Sharelo's server answers (073). "No connection" is no answer at all, or a page of the network in between
 * (Cloudflare's 502 while our server is down): for the person it is the same as a tunnel.
 */
let online = typeof navigator === "undefined" || navigator.onLine !== false;
const listeners = new Set<() => void>();
const returns = new Set<() => void>();

function set(next: boolean) {
  if (next === online) return;
  online = next;
  for (const l of listeners) l();
  if (next) for (const r of returns) r();
}

export const isOnline = () => online;
export const serverAnswered = () => set(true);
export const noAnswer = () => set(false);

/** Runs each time the connection comes back. */
export function onReturn(run: () => void): () => void {
  returns.add(run);
  return () => void returns.delete(run);
}

const subscribe = (l: () => void) => {
  listeners.add(l);
  return () => void listeners.delete(l);
};
export const useOnline = (): boolean => useSyncExternalStore(subscribe, isOnline);

const BETWEEN = new Set([502, 503, 504, ...Array.from({ length: 11 }, (_, i) => 520 + i)]);

/** `code` is "network" when the body was not our JSON: our own 502 and 503 answers (Google off, mail not sent) are answers. */
export function isNoConnection(status: number, code: string): boolean {
  return status === 0 || (BETWEEN.has(status) && code === "network");
}
