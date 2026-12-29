// The one-time "Make <group> your main group (Home)?" prompt (051). "Not now" is remembered per
// device, per profile and group. Storage can throw (private mode): then the prompt simply shows.

import { kept } from "./demo";

const key = (profileId: number, groupId: number) => `sharelo.mainPrompt.${profileId}.${groupId}`;

export function promptDismissed(profileId: number, groupId: number): boolean {
  try {
    return kept.getItem(key(profileId, groupId)) === "dismissed";
  } catch {
    return false;
  }
}

export function dismissPrompt(profileId: number, groupId: number): void {
  try {
    kept.setItem(key(profileId, groupId), "dismissed");
  } catch {
    // not remembered on this device; the prompt shows again next time
  }
}

type PromptViewer = { authenticated?: boolean; profile?: { id?: number; main_group_id?: number | null } | null } | undefined;
type PromptGroup = { id: number; my_member_id?: number | null; members: { id: number; profile_id?: number | null }[] };

/** Shown to a signed-in profile with no main group that has its own (profile) member here. */
export function shouldPromptMain(me: PromptViewer, group: PromptGroup): boolean {
  const profile = me?.authenticated ? me.profile : null;
  if (!profile || profile.id == null || profile.main_group_id != null) return false;
  const mine = group.members.find((m) => m.id === group.my_member_id);
  if (!mine || mine.profile_id !== profile.id) return false;
  return !promptDismissed(profile.id, group.id);
}

/** The confirm sheet's one sentence (ticket 051). */
export function mainGroupSentence(next: string, current: string | null): string {
  if (current == null) return `${next} becomes your Home and your other groups are linked to it.`;
  return `Your linked groups will feed ${next} instead of ${current}; other people's Home doesn't change.`;
}
