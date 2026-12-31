// Ticket 076, ADR 032: between whom something new is split. The twin of
// `ledger/services/sharing.py`: a person whose access ended keeps their name, their past expenses
// and their balance, but gets no share of anything new. Balances, filters and Insights are about
// what happened, so they go on listing `group.members`.

interface MemberLike {
  id: number;
  display_name?: string;
  status?: string;
}

interface RowLike {
  payers: { member: number }[];
  splits: { member: number }[];
}

export const isEnded = (m: MemberLike): boolean => m.status === "ended";

export const sharingIds = (group: { members: MemberLike[] }): number[] => group.members.filter((m) => !isEnded(m)).map((m) => m.id);

/** The group as a split sees it: `members` are the people it is between, `everyone` all names.
 *  With a stored expense, whoever is in it already stays in it. */
export type SplitGroup<G extends { members: MemberLike[] }> = G & { everyone: G["members"] };

export function splitGroup<G extends { members: MemberLike[] }>(group: G, row?: RowLike): SplitGroup<G> {
  const inIt = new Set(row ? [...row.payers, ...row.splits].map((p) => p.member) : []);
  return { ...group, members: group.members.filter((m) => !isEnded(m) || inIt.has(m.id)), everyone: group.members };
}

/** Names a late bill may still be entered for, on purpose; nothing chooses them by itself. */
export const endedOthers = <M extends MemberLike>(group: { members: M[]; everyone: M[] }): M[] => group.everyone.filter((m) => !group.members.some((x) => x.id === m.id));

export const ENDED_MARK = "access ended";

/** The member ids a stored split names. */
export function namedIds(raw: unknown): number[] {
  const params = raw as Record<string, unknown> | undefined;
  const maps = ["basis_points", "cents", "shares"].flatMap((key) => Object.keys((params?.[key] ?? {}) as Record<string, number>).map(Number));
  return typeof params?.other_id === "number" ? [...maps, params.other_id] : maps;
}

/** The person without access a stored split names, if any: such a split rests until they are back. */
export function endedNamed(group: { members: MemberLike[] }, params: unknown): string | null {
  const ids = namedIds(params);
  return group.members.find((m) => isEnded(m) && ids.includes(m.id))?.display_name ?? null;
}

export const restsText = (name: string) => `Names ${name}, whose access ended. This split is not used.`;
