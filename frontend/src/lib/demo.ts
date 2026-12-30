/**
 * Ticket 085 (ADR 040): the same app, opened under `/demo`, is a demo. It talks to `/demo/api/…` and keeps its things on
 * this device under names of its own, so a real account in the same browser is never touched. Everything that differs in
 * a demo asks `inDemo()`.
 */
const underDemo = () => typeof window !== "undefined" && /^\/demo(\/|$)/.test(window.location.pathname);

let demo = underDemo();

/** Does not change while a page is open: every link inside the app stays under `/demo`. */
export const inDemo = (): boolean => demo;
export const setDemoForTests = (on: boolean): void => void (demo = on);

/** The app's own address in front of every route; "" outside a demo. */
export const appBase = (): string => (demo ? "/demo" : "");
/** The one place that knows where the API is. `path` starts with "/". */
export const apiUrl = (path: string): string => `${appBase()}/api${path}`;
/** A name in the browser: databases, locks, channels, and the keys of `kept`. */
export const ownName = (name: string): string => (demo ? `${name}-demo` : name);

/** The browser's storage, with the demo's keys apart. Throws where the browser refuses, as `localStorage` does. */
export const kept = {
  getItem: (key: string) => window.localStorage.getItem(ownName(key)),
  setItem: (key: string, value: string) => window.localStorage.setItem(ownName(key), value),
  removeItem: (key: string) => window.localStorage.removeItem(ownName(key)),
};

/** The server's sentences (backend/sharelo/demo/rules.py), shown before anybody fills in a form. */
export const NOT_IN_DEMO = {
  invite: "Not in the demo: inviting people needs an account.",
  receipts: "Not in the demo: receipts need an account.",
  import: "Not in the demo: importing needs an account.",
  push: "Not in the demo: notifications need an account.",
  remind: "Not in the demo: reminders go only to real people.",
  payment: "Not in the demo: payment details need an account.",
  account: "Not in the demo: this belongs to a real account.",
} as const;

// ---- the end ----

let ended = false;
const watching = new Set<() => void>();

/** The server said that this demo is over. Every page then gives way to "This demo has ended". */
export function demoEnded(): void {
  if (!demo || ended) return;
  ended = true;
  watching.forEach((tell) => tell());
}
export const hasEnded = (): boolean => ended;
export function onDemoEnd(tell: () => void): () => void {
  watching.add(tell);
  return () => void watching.delete(tell);
}
export const setEndedForTests = (on: boolean): void => void (ended = on);

/** Outside the demo, so a whole page load and not a route. */
export const SIGN_UP = "/login?new";
export const FRONT_PAGE = "/";
export const demoAddress = (groupId: number | null): string => (groupId === null ? "/demo/groups" : `/demo/g/${groupId}/expenses`);
