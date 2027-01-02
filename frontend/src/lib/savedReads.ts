import { useSyncExternalStore } from "react";

import { useOnline } from "./connection";
import { device } from "./deviceStore";

/**
 * Which answers stay on the device for reading without a connection (073). Every GET address of the
 * API has a line here, so a new one needs a decision (`guard/saved-reads.test.ts`).
 */
type Keep = boolean | ((query: URLSearchParams) => boolean);

/** Expense pages without a filter: searching and filtering need the server. */
const unfiltered = (q: URLSearchParams) => [...q.keys()].every((k) => k === "page" || k === "sort");

export const DECISIONS: Record<string, Keep> = {
  "/me": true,
  "/about/": true, // 084: the privacy page and the terms open offline too
  "/groups/": true,
  "/groups/{group_id}/": true,
  "/categories/": true,
  "/groups/{group_id}/category-defaults/": true,
  "/groups/{group_id}/descriptions/": (q) => !q.has("text"),
  "/groups/{group_id}/expenses/": unfiltered,
  "/groups/{group_id}/trip/": true,
  "/groups/{group_id}/pantry/": true,
  "/groups/{group_id}/meals/": true, // 096: favourites and the plan are wanted in the kitchen
  "/groups/{group_id}/shopping/": true,
  "/groups/{group_id}/shopping/suggestions/": true,
  "/groups/{group_id}/trip/summary/": true,
  "/trips/compare/": true,
  "/groups/{group_id}/balances/": true,
  "/groups/{group_id}/settlements/": true,
  "/groups/{group_id}/recurring/": true,
  "/groups/{group_id}/recurring/status/": true,
  "/groups/{group_id}/recurring/upcoming/": true,
  "/groups/{group_id}/subscriptions/": true,
  "/groups/{group_id}/analytics/": true,
  "/groups/{group_id}/analytics/look-ahead/": true,
  "/groups/{group_id}/analytics/people/": true,
  "/groups/{group_id}/analytics/year/": true,
  "/home/analytics/": true,
  "/home/analytics/look-ahead/": true,
  "/home/analytics/people/": true,
  "/home/analytics/year/": true,
  "/home/analytics/trip/{group_id}/": true,
  "/home/expenses/": unfiltered,
  // Not kept: it is about the account or the bank, a file, a look at a link, or it needs the server anyway.
  "/account/delete": false,
  "/account/export": false,
  "/account/own-names/": false,
  "/account/payment-details": false,
  "/bank-formats/": false,
  "/categories/{cid}/merge/": false,
  "/groups/{group_id}/analytics/people/export/": false,
  "/groups/{group_id}/analytics/year/export/": false,
  "/groups/{group_id}/bank-imports/{batch_id}/": false,
  "/groups/{group_id}/bank-rows/": false,
  "/groups/{group_id}/bank-rows/{row_id}/link-targets": false,
  "/groups/{group_id}/budgets/": false,
  "/groups/{group_id}/budgets/status/": false,
  "/groups/{group_id}/budgets/suggestion/": false,
  "/groups/{group_id}/expenses/export/": false,
  "/groups/{group_id}/expenses/{eid}/receipts/{public_id}/": false,
  "/groups/{group_id}/merchants/": false,
  // 083: somebody else's bank details, asked for when they are needed.
  "/groups/{group_id}/pay/{mid}/": false,
  "/groups/{group_id}/rate/": false,
  "/groups/{group_id}/shop-rules/": false,
  "/groups/{group_id}/summary/": false,
  "/home/analytics/people/export/": false,
  "/home/analytics/year/export/": false,
  "/home/expenses/export/": false,
  "/join/{token}/": false,
  "/notifications": false,
  "/splitwise/people/": false,
};

const PATTERNS = Object.entries(DECISIONS).map(([template, keep]) => ({ re: new RegExp(`^${template.replace(/\{[a-z_]+\}/g, "[^/]+")}$`), keep }));

export function isKept(path: string): boolean {
  const [route, query = ""] = path.split("?");
  const keep = PATTERNS.find((p) => p.re.test(route))?.keep ?? false;
  return typeof keep === "function" ? keep(new URLSearchParams(query)) : keep;
}

// ---- "As of" ----

/** Per address: when the answer on the screen was given, and whether it is a saved one. */
let times: Record<string, { at: number; saved: boolean }> = {};
const listeners = new Set<() => void>();

export function noteAnswer(path: string, at: number, saved: boolean): void {
  times = { ...times, [path]: { at, saved } };
  for (const l of listeners) l();
}
export function forgetTimes(): void {
  times = {};
  for (const l of listeners) l();
}

const subscribe = (l: () => void) => {
  listeners.add(l);
  return () => void listeners.delete(l);
};

/** The oldest answer among these addresses (each may be a beginning), while they are not known to be fresh. */
export function useAsOf(starts: string[]): number | null {
  const online = useOnline();
  const all = useSyncExternalStore(subscribe, () => times);
  const shown = Object.entries(all).filter(([path, t]) => starts.some((s) => path.startsWith(s)) && (!online || t.saved));
  return shown.length > 0 ? Math.min(...shown.map(([, t]) => t.at)) : null;
}

// ---- whose data this is ----

interface MeLike {
  profile: { id: number } | null;
  guest_memberships: number[];
}
export const isMe = (body: unknown): body is MeLike => typeof body === "object" && body !== null && "guest_memberships" in body && "authenticated" in body;

/** Each fresh answer about who is signed in: another person, or nobody, ends what was kept for the last one. */
export async function noteMe(me: MeLike): Promise<void> {
  const store = device();
  if (!store) return;
  const who = me.profile ? `profile ${me.profile.id}` : me.guest_memberships.length > 0 ? "guest" : "nobody";
  const last = await store.owner();
  if (last === who) return;
  if (last !== null) {
    await store.eraseReads();
    forgetTimes();
  }
  await store.setOwner(who);
}
