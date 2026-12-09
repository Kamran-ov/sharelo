// Splitwise API import page (046): pure helpers. The key itself never passes through here; the
// page holds it in component state and hands it to `api()` as a header.
import { ApiError, type SplitwiseApiPreview, type SplitwisePeople, type SplitwiseStats } from "../api";
import { formatMoney } from "./money";

export const KEY_HEADER = "X-Splitwise-Key";

export type AccountChoice = { profile: number };
export type PersonChoice = number | "me" | "new" | "ignore" | AccountChoice;
export type People = Record<string, PersonChoice>;
export type Person = SplitwiseStats["people"][number];
export type MemberRef = { id: number; display_name: string; profile_id?: number | null };
export type Account = SplitwisePeople["accounts"][number];
export type Remembered = SplitwisePeople["remembered"][number];
export type Target = { kind: "new"; name: string; currency: string } | { kind: "existing"; groupId: number | null };
export type BalanceStatus = SplitwiseApiPreview["balances"][number]["status"];
export type BalanceLine = SplitwiseApiPreview["balances"][number];
export type Explain = NonNullable<BalanceLine["explain"]>;
export type ExplainRow = Explain["rows"][number];

export const keyHeaders = (apiKey: string): Record<string, string> => ({ [KEY_HEADER]: apiKey.trim() });

const fold = (s: string) => s.trim().toLocaleLowerCase();

/** The choice a remembered match (050) stands for; the server already resolved it against the
 * target group: a member there, an account to add, or a new person. */
export function rememberedChoice(r: Remembered): PersonChoice {
  if (r.member_id !== null) return r.member_id;
  if (r.profile_id !== null) return { profile: r.profile_id };
  return "new";
}

export function sameChoice(a: PersonChoice | undefined, b: PersonChoice | undefined): boolean {
  if (typeof a === "object" && typeof b === "object") return a.profile === b.profile;
  return a === b;
}

/** True when a person's current choice is the one an earlier import remembered: the page marks it
 * "remembered" so it never looks like a plain default. */
export function isRemembered(swUserId: number, choice: PersonChoice | undefined, remembered: Remembered[]): boolean {
  const r = remembered.find((x) => x.splitwise_user_id === swUserId);
  return r !== undefined && sameChoice(choice, rememberedChoice(r));
}

/**
 * Starting choices on "Match people": the Splitwise user who owns the key is Me; a person an
 * earlier import matched gets that match again (050); otherwise, in an existing group, a person
 * whose full or first name matches exactly one other member is that member; everyone else is a
 * new person. Never a guess between two members, and never an account by name alone.
 */
export function defaultPeople(people: Person[], members: MemberRef[], myMemberId: number | null, remembered: Remembered[] = []): People {
  const others = members.filter((m) => m.id !== myMemberId);
  const memory = new Map(remembered.map((r) => [r.splitwise_user_id, r]));
  const out: People = {};
  for (const p of people) {
    if (p.is_me) {
      out[String(p.sw_user_id)] = "me";
      continue;
    }
    const r = memory.get(p.sw_user_id);
    if (r !== undefined) {
      out[String(p.sw_user_id)] = rememberedChoice(r);
      continue;
    }
    const first = p.name.split(" ")[0] ?? p.name;
    const hits = others.filter((m) => fold(m.display_name) === fold(p.name) || fold(m.display_name) === fold(first));
    out[String(p.sw_user_id)] = hits.length === 1 ? hits[0].id : "new";
  }
  return out;
}

/** Accounts offered next to the members: one already in the group is offered as that member. */
export function accountOptions(accounts: Account[], members: MemberRef[]): Account[] {
  const inGroup = new Set(members.map((m) => m.profile_id).filter((id) => id !== null && id !== undefined));
  return accounts.filter((a) => !inGroup.has(a.profile_id));
}

/** `<select>` values: member ids as digits, accounts as `p:<profile id>`. */
export function choiceValue(c: PersonChoice | undefined): string {
  if (c === undefined) return "";
  return typeof c === "object" ? `p:${c.profile}` : String(c);
}

export function fromSelect(v: string): PersonChoice {
  if (v === "me" || v === "new" || v === "ignore") return v;
  if (v.startsWith("p:")) return { profile: Number(v.slice(2)) };
  return Number(v);
}

export function targetBody(target: Target): { group_id: number } | { new: { name: string; currency: string } } | null {
  if (target.kind === "existing") return target.groupId === null ? null : { group_id: target.groupId };
  const name = target.name.trim();
  if (!name || !/^[A-Z]{3}$/.test(target.currency)) return null;
  return { new: { name, currency: target.currency } };
}

/** "Start importing" needs at least one ticked group, each with a usable target. */
export function canStart(ticked: number[], targets: Record<number, Target>): boolean {
  if (ticked.length === 0) return false;
  return ticked.every((id) => targets[id] !== undefined && targetBody(targets[id]) !== null);
}

export function retryText(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined) return "in a few minutes";
  if (seconds < 60) return `in ${seconds} second${seconds === 1 ? "" : "s"}`;
  const minutes = Math.ceil(seconds / 60);
  return `in ${minutes} minute${minutes === 1 ? "" : "s"}`;
}

/** What to show for a failed Splitwise call (connect, stats, preview). */
export function splitwiseErrorText(e: unknown): string {
  if (!(e instanceof ApiError)) return "Something went wrong";
  switch (e.code) {
    case "splitwise_key_invalid":
      return "Splitwise did not accept this key. Copy it again from secure.splitwise.com/apps.";
    case "splitwise_rate_limited":
      return `Splitwise is limiting requests. Try again ${retryText(e.data?.retry_after_seconds as number | null | undefined)}.`;
    case "splitwise_unavailable":
      return "Splitwise did not answer. Try again.";
    case "splitwise_forbidden":
      return "Splitwise refused the request (403). Try again later.";
    case "missing_api_key":
      return "Paste your Splitwise API key first.";
    default:
      return e.detail || e.code;
  }
}

export const LOST_ANSWER =
  "We lost the answer from the server. The import may have finished — press Preview again to see.";

/**
 * Import's failure text. Behind Cloudflare a request over ~100 s comes back as a 524 (or the
 * connection drops) while the server may still commit; such an answer is never "failed". A
 * JSON refusal from our API is the real reason.
 */
export function importFailureText(e: unknown): { text: string; maybeDone: boolean } {
  if (e instanceof ApiError) {
    if (e.status === 0 || e.status === 524 || e.status >= 520 || e.code === "network") return { text: LOST_ANSWER, maybeDone: true };
    return { text: splitwiseErrorText(e), maybeDone: false };
  }
  return { text: LOST_ANSWER, maybeDone: true };
}

export const BALANCE_TEXT: Record<BalanceStatus, string> = {
  ok: "Equal",
  ok_adjusted: "Equal after a 1-cent rounding fix",
  diff: "Differs",
  not_compared: "Other currency, not compared",
};

/** The preview's balance cell: ✓ for both kinds of equal, ✗ for a difference, plain for a
 * currency that is not compared. */
export function balanceStatusLabel(status: BalanceStatus): string {
  if (status === "ok" || status === "ok_adjusted") return `✓ ${BALANCE_TEXT[status]}`;
  if (status === "diff") return `✗ ${BALANCE_TEXT[status]}`;
  return BALANCE_TEXT[status];
}

export type StatsState = { state: "loading" } | { state: "ok"; stats: SplitwiseStats } | { state: "error"; text: string };

/**
 * Loads every card's stats one request at a time, in list order, reporting each as it lands. A
 * failure (a 429 above all) marks only that card; the queue goes on with the next one.
 */
export async function loadStatsQueue(
  ids: number[],
  fetchOne: (id: number) => Promise<SplitwiseStats>,
  report: (id: number, state: StatsState) => void,
  cancelled: () => boolean = () => false,
): Promise<void> {
  for (const id of ids) {
    if (cancelled()) return;
    try {
      const stats = await fetchOne(id);
      if (!cancelled()) report(id, { state: "ok", stats });
    } catch (e) {
      if (!cancelled()) report(id, { state: "error", text: splitwiseErrorText(e) });
    }
  }
}

export function dateRange(stats: SplitwiseStats): string {
  if (!stats.first_date || !stats.last_date) return "no expenses";
  return stats.first_date === stats.last_date ? stats.first_date : `${stats.first_date} to ${stats.last_date}`;
}

const signedMoney = (cents: number) => (cents > 0 ? "+" : "") + formatMoney(cents);
const SHORT_MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const shortDate = (iso: string) => `${Number(iso.slice(8, 10))} ${SHORT_MONTHS[Number(iso.slice(5, 7)) - 1]}`;

/** Both preview numbers with their own currency (051): Splitwise's is in the line's currency,
 * ours always in the group's, so a foreign line never reads as two amounts of one currency. */
export function balanceNumbers(b: BalanceLine): string {
  return `Splitwise ${signedMoney(b.splitwise_cents)} ${b.currency} · after import ${signedMoney(b.ours_cents)} ${b.ours_currency}`;
}

export type ExplainLine = { key: string; kind: "in_currency" | "row" | "unexplained" | "conversions" | "conversion" | "rates"; text: string };

function notImported(r: ExplainRow): string {
  if (r.why === "deleted_here") return "not imported: deleted in this group";
  if (r.held_by) return `not imported: held by ${r.held_by.name}`;
  return "not imported: held by another Sharelo group";
}

/**
 * "Why it differs" under a foreign balance line (051 §3): the difference in the line's own
 * currency, the Splitwise rows not imported with their amount in it, what no row carries, then
 * the currency conversions (their own currency; Splitwise gives no amount in X), and the
 * rates-and-rounding part in the group currency. The server's numbers add up; nothing is
 * computed here but the words.
 */
export function explainLines(b: BalanceLine): ExplainLine[] {
  const e = b.explain;
  if (!e) return [];
  const x = b.currency;
  const g = b.ours_currency;
  const inX = e.in_currency_cents;
  const compare = inX > 0 ? `${signedMoney(inX)} more than` : inX < 0 ? `${formatMoney(-inX)} less than` : "the same as";
  const lines: ExplainLine[] = [{ key: "in", kind: "in_currency", text: `In ${x}: Splitwise ${compare} the ${x} expenses imported` }];
  for (const r of e.rows) {
    if (r.x_cents === null) continue;
    lines.push({ key: `row-${r.sw_id}`, kind: "row", text: `${r.description}: ${signedMoney(r.x_cents)} ${x}, ${shortDate(r.date)} · ${notImported(r)}` });
  }
  if (e.unexplained_cents !== 0) {
    lines.push({ key: "unexplained", kind: "unexplained", text: `Not in any ${x} expense: ${signedMoney(e.unexplained_cents)} ${x}` });
  }
  const conversions = e.rows.filter((r) => r.x_cents === null);
  if (conversions.length > 0) {
    lines.push({ key: "conversions", kind: "conversions", text: "Splitwise currency conversions on this group:" });
    for (const r of conversions) {
      lines.push({
        key: `conv-${r.sw_id}`,
        kind: "conversion",
        text: `${r.description}: ${signedMoney(r.own_cents)} ${r.currency_code}, ${shortDate(r.date)} · amount in ${x} not given by Splitwise`,
      });
    }
  }
  lines.push({ key: "rates", kind: "rates", text: `Rates and rounding: ${signedMoney(e.rates_cents)} ${g}` });
  return lines;
}
