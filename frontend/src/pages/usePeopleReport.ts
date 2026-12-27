// Ticket 063: Compare people — the data, the choices in the URL and the links behind each number,
// shared by the phone page and the desktop dashboard, so both show the same figures.
import { useQuery } from "@tanstack/react-query";

import { api, type GroupDetail, type Schemas } from "../api";
import { anyRange, monthKeyName, monthSpan, rangeMonths, shortDate, type AnyPeriod } from "../lib/insights";
import { lensListLink, readKind, type Kind, type Lens, type Measure, type Person } from "../lib/people";
import type { InsightsState } from "./useInsightsData";

export type PeopleReport = Schemas["PeopleReport"];
export type PersonFigure = PeopleReport["people"][number];
export type PeopleCategory = PeopleReport["categories"][number];

type Range = { from: string; to: string };
export type TimeGroup = { key: string; label: string; name: string; range: Range; cents: { person: Person; cents: number }[] };

const lastDay = (month: string) => new Date(Number(month.slice(0, 4)), Number(month.slice(5, 7)), 0).getDate();

function usePeople(path: string, params: Record<string, string>, enabled = true) {
  const query = new URLSearchParams(params).toString();
  return useQuery({ queryKey: ["insights", path, query], queryFn: () => api<PeopleReport>("GET", `${path}?${query}`), enabled });
}

/** `months`: how many months the over-time chart shows for a single month (phone 6, desktop 12). */
export function usePeopleCompare(group: GroupDetail, state: InsightsState, period: AnyPeriod, months: number) {
  const { scope, params, people, write } = state;
  const path = scope === "home" ? "/home/analytics/people/" : `/groups/${group.id}/analytics/people/`;
  const kind = readKind(params);
  const range = anyRange(period);
  const id = (key: string) => (/^\d+$/.test(params.get(key) ?? "") ? (params.get(key) as string) : null);
  const known = (key: string) => people.some((p) => String(p.id) === id(key));
  // A pair naming someone unknown falls back to the default pair; the pickers show who is compared.
  const pair: Record<string, string> = known("a") && known("b") && id("a") !== id("b") ? { a: id("a") as string, b: id("b") as string } : {};
  const category = id("in");
  const shared: Record<string, string> = kind === "all" ? {} : { kind };

  const report = usePeople(path, { ...range, ...shared, ...pair });
  const inside = usePeople(path, { ...range, ...shared, ...pair, category: category ?? "" }, category !== null);
  const wide = period.kind === "month" ? monthSpan(period, months) : range;
  const time = usePeople(path, { ...wide, ...shared, ...pair });
  // 072: the three questions above as one file.
  const source = {
    route: path,
    query: new URLSearchParams({ ...range, ...shared, ...pair, ...(category ? { category } : {}), over_from: wide.from, over_to: wide.to }).toString(),
  };

  const person = (pid: number): Person => people.find((p) => p.id === pid) ?? { id: pid, label: "?", slot: 1 };
  const link = (pid: number, o: { measure?: Measure; kind?: Kind; category?: string; range?: Range } = {}) => {
    const lens: Lens = { person: person(pid), measure: o.measure ?? "spent" };
    return lensListLink(lens, { scope, groupId: group.id, mainGroupId: state.mainGroupId ?? group.id, range: o.range ?? range, kind: o.kind ?? kind, category: o.category });
  };

  const overTime = (r: PeopleReport): TimeGroup[] => {
    const cents = new Map(r.over_time.rows.map((row) => [row.key, new Map(row.people.map((c) => [c.person, c.cents]))]));
    const of = (key: string) => people.map((p) => ({ person: p, cents: cents.get(key)?.get(p.id) ?? 0 }));
    if (r.over_time.unit === "day") {
      return r.over_time.rows.map((row) => ({ key: row.key, label: String(Number(row.key.slice(8, 10))), name: `${shortDate(row.key)} ${row.key.slice(0, 4)}`, range: { from: row.key, to: row.key }, cents: of(row.key) }));
    }
    return rangeMonths(wide.from, wide.to).map((m) => {
      const [first, last] = [`${m.key}-01`, `${m.key}-${lastDay(m.key)}`];
      // A free range can start or end inside a month: the link asks for the part that was counted.
      return { key: m.key, label: m.label, name: monthKeyName(m.key), range: { from: first < wide.from ? wide.from : first, to: last > wide.to ? wide.to : last }, cents: of(m.key) };
    });
  };

  return {
    kind,
    setKind: (k: Kind) => write({ kind: k === "all" ? null : k }),
    category,
    openCategory: (key: string | null) => write({ in: key }, key === null),
    setPair: (a: number, b: number) => write({ a: String(a), b: String(b), scope }),
    report,
    inside,
    time,
    source,
    overTime,
    person,
    link,
  };
}

export type PeopleCompare = ReturnType<typeof usePeopleCompare>;
