// "Still there?" (094) is asked at most once in 7 days and can be switched off, per device and group: one person's phone
// does not decide for the other. Storage can throw (private mode): then the question simply comes.

import { kept } from "./demo";
import { addDays } from "./pantry";

export const QUIET_FOR_DAYS = 7;
const OFF = "off";
const key = (groupId: number) => `sharelo.stillThere.${groupId}`;

/** "off", the day it was last answered, or null. */
function stored(groupId: number): string | null {
  try {
    return kept.getItem(key(groupId));
  } catch {
    return null;
  }
}
function store(groupId: number, value: string | null): void {
  try {
    if (value === null) kept.removeItem(key(groupId));
    else kept.setItem(key(groupId), value);
  } catch {
    // not remembered on this device; the question comes again next time
  }
}

export const asksStillThere = (groupId: number): boolean => stored(groupId) !== OFF;
export const switchStillThere = (groupId: number, on: boolean): void => store(groupId, on ? null : OFF);
export const answeredStillThere = (groupId: number, today: string): void => {
  if (asksStillThere(groupId)) store(groupId, today);
};
export function mayAskStillThere(groupId: number, today: string): boolean {
  const last = stored(groupId);
  if (last === null) return true;
  // A day in the future is a clock that was wrong: it must not silence the question for ever.
  return last !== OFF && (last > today || addDays(last, QUIET_FOR_DAYS) <= today);
}
