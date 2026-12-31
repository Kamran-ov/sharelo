import { useSyncExternalStore } from "react";

import type { Me } from "../api";
import { kept } from "./demo";

/**
 * "Did you pay 34.20 to Joris?" (083). Opening a payment link records nothing, so the app has to ask
 * afterwards, also when the phone has thrown the page away meanwhile. That is why the open question
 * is kept on this device. It never holds a payment detail.
 */
export interface PayQuestion {
  /** Whose question: an account, or null and then the guest member `from`. */
  profile: number | null;
  groupId: number;
  groupName: string;
  from: number;
  to: number;
  name: string;
  cents: number;
  currency: string;
  /** The newest payment this device knew of; two devices that saw the same debt send the same. */
  after: number;
  /** The day of the payment, by this device's clock. */
  date: string;
  /** When it was asked, in milliseconds. */
  at: number;
}

const KEY = "sharelo.payQuestions";
export const ASK_FOR_MS = 7 * 24 * 60 * 60 * 1000;

const NONE: PayQuestion[] = [];
let questions = load();
/** Asked or put aside since the app was opened. Closing is not an answer: it comes back at the next start. */
let aside = new Set<string>();
/** Answered in another tab, so this one stops asking. */
const elsewhere = new Set<string>();
const listeners = new Set<() => void>();

export const questionId = (q: Pick<PayQuestion, "groupId" | "from" | "to">) => `${q.groupId}:${q.from}:${q.to}`;

function load(): PayQuestion[] {
  try {
    const raw = kept.getItem(KEY);
    const rows: unknown = raw ? JSON.parse(raw) : null;
    return Array.isArray(rows) ? (rows as PayQuestion[]) : NONE;
  } catch {
    return NONE; // blocked storage or a broken value: nothing to ask
  }
}

function store(next: PayQuestion[]): void {
  questions = next;
  try {
    if (next.length > 0) kept.setItem(KEY, JSON.stringify(next));
    else kept.removeItem(KEY);
  } catch {
    // It is still asked while this page is open.
  }
  for (const l of listeners) l();
}

if (typeof window !== "undefined") {
  // Answered in another tab.
  window.addEventListener("storage", (e) => {
    if (e.key !== KEY && e.key !== null) return;
    const before = questions;
    questions = load();
    // A new one belongs to the tab where the link was opened.
    for (const q of questions) if (!before.some((x) => questionId(x) === questionId(q))) aside.add(questionId(q));
    for (const q of before) if (!questions.some((x) => questionId(x) === questionId(q))) elsewhere.add(questionId(q));
    for (const l of listeners) l();
  });
}

/** Something was done to pay. The open sheet asks; after a restart the app does. */
export function askLater(q: PayQuestion): void {
  aside.add(questionId(q));
  elsewhere.delete(questionId(q));
  store([...load().filter((x) => questionId(x) !== questionId(q)), q]);
}

export function putAside(q: PayQuestion): void {
  aside.add(questionId(q));
  for (const l of listeners) l();
}

/** Yes, No, or taken over by the Settle form. */
export function answered(q: PayQuestion): void {
  store(load().filter((x) => questionId(x) !== questionId(q)));
}

export const forgetPayQuestions = (): void => store(NONE);

export function isMyQuestion(q: PayQuestion, me: Me | undefined): boolean {
  if (!me) return false;
  return q.profile !== null ? me.profile?.id === q.profile : me.guest_memberships.includes(q.from);
}

/** The question the app asks on its own: from before it was opened, mine, and not older than a week. */
export function dueQuestion(all: PayQuestion[], me: Me | undefined, now: number): PayQuestion | null {
  return all.find((q) => !aside.has(questionId(q)) && isMyQuestion(q, me) && now - q.at <= ASK_FOR_MS) ?? null;
}

const subscribe = (l: () => void) => {
  listeners.add(l);
  return () => void listeners.delete(l);
};
export const usePayQuestions = (): PayQuestion[] => useSyncExternalStore(subscribe, () => questions);

export const useAnsweredElsewhere = (q: PayQuestion): boolean => useSyncExternalStore(subscribe, () => elsewhere.has(questionId(q)));

/** As after closing and opening the app. */
export function reopenForTests(): void {
  aside = new Set();
  elsewhere.clear();
  questions = load();
}
