import { kept } from "./demo";

// Ticket 069 §8: the group the home-screen shortcut adds to = the last one opened on this device.
// Only a hint: `/add` checks it against the server's list, so a group left since is never used.
const KEY = "sharelo.lastGroup";

export function rememberGroup(id: number): void {
  try {
    kept.setItem(KEY, String(id));
  } catch {
    // blocked storage: the shortcut opens the main group
  }
}

export function lastGroup(): number | null {
  try {
    const raw = kept.getItem(KEY);
    return raw && /^\d+$/.test(raw) ? Number(raw) : null;
  } catch {
    return null;
  }
}

export function forgetGroup(): void {
  try {
    kept.removeItem(KEY);
  } catch {
    // nothing was stored
  }
}

/** Where the shortcut adds: the last group if it is still there, else the main one, else the first. */
export function shortcutGroup<T extends { id: number; is_main: boolean }>(groups: T[], last: number | null): T | undefined {
  return groups.find((g) => g.id === last) ?? groups.find((g) => g.is_main) ?? groups[0];
}
