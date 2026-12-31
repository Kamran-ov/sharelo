import { otherOf, type Who } from "./presets";
import type { FormValues } from "./expenseBody";

// Ticket 069 §3: who paid and how it is split, as one tap. The order never changes with use, so a
// habit cannot hit the wrong button.

export interface WhoHowGroup {
  is_solo?: boolean;
  my_member_id: number | null;
  members: { id: number; display_name: string }[];
  /** 076: also those whose access ended, who may still have paid a late bill. */
  everyone?: { id: number; display_name: string }[];
}

export interface WhoHow {
  key: "equal" | "only_me" | "only_other" | "all_for_other" | "other_paid_equal";
  label: string;
  payerId: number;
  who: Who;
}

type Chosen = Pick<FormValues, "payerId" | "who" | "percent" | "mode" | "subset">;

export function whoHowButtons(group: WhoHowGroup): WhoHow[] {
  const ids = group.members.map((m) => m.id);
  if (group.is_solo || ids.length < 2) return [];
  const me = group.my_member_id ?? ids[0];
  const two = ids.length === 2;
  const first: WhoHow[] = [
    { key: "equal", label: "Split equally", payerId: me, who: two ? "half" : "equal" },
    { key: "only_me", label: "Only me", payerId: me, who: "personal" },
  ];
  if (!two) return first;
  const other = otherOf(me, ids);
  const name = group.members.find((m) => m.id === other)?.display_name ?? "?";
  return [
    ...first,
    { key: "only_other", label: `Only ${name}`, payerId: other, who: "personal" },
    { key: "all_for_other", label: `I paid all for ${name}`, payerId: me, who: "all_other" },
    { key: "other_paid_equal", label: `${name} paid, split`, payerId: other, who: "half" },
  ];
}

export const isChosen = (b: WhoHow, v: Chosen): boolean => v.mode === "none" && v.who === b.who && v.payerId === b.payerId;

/** What will be saved, in words. No cents: the server does the rounding. */
export function whoHowSentence(v: Chosen, group: WhoHowGroup): string {
  const ids = group.members.map((m) => m.id);
  const name = (id: number, me: string) => (id === group.my_member_id ? me : ((group.everyone ?? group.members).find((m) => m.id === id)?.display_name ?? "?"));
  const other = otherOf(v.payerId, ids);
  const how = () => {
    if (v.mode === "exact") return "exact amounts";
    if (v.mode === "shares") return "by shares";
    if (v.mode === "subset") return `split equally among ${v.subset.map((id) => name(id, "you")).join(", ")}`;
    switch (v.who) {
      case "half":
      case "equal":
        return "split equally";
      case "personal":
        return `only for ${name(v.payerId, "you")}`;
      case "all_other":
        return `all for ${name(other, "you")}`;
      case "custom":
        return `${name(v.payerId, "Me")} ${v.percent}%, ${name(other, "Me")} ${100 - v.percent}%`;
      case null:
        return "custom split";
    }
  };
  return `${name(v.payerId, "You")} paid · ${how()}`;
}
