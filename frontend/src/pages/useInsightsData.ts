// Insights data shared by the phone pages and the desktop dashboard (054): the report query, the
// period in the URL, the remembered compare/trips choices and the scope. The phone pages read
// these with their DOM unchanged; the desktop screen reads the same hooks, so the default period
// and every request are the same on both layouts (054 KEY).
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useSearchParams } from "react-router-dom";

import { api, type GroupDetail, type Schemas } from "../api";
import { useMe } from "../auth";
import type { Bar } from "../components/charts";
import {
  chooseScope,
  insightScopes,
  periodSearch,
  phonePeriod,
  PREF_COMPARE,
  PREF_SCOPE,
  PREF_TRIPS,
  readPeriod,
  readPref,
  writePref,
  type AnyPeriod,
  type Compare,
  type InsightScope,
  type Period,
  type TripsMode,
} from "../lib/insights";
import { localToday } from "../lib/dates";
import type { LookAhead } from "../lib/lookAhead";
import { LENS_KEYS, mapPerson, peopleOf, readLens, type Measure } from "../lib/people";
import { groupKey } from "./GroupShell";

export type Report = Schemas["Analytics"];
export type ReportRow = Report["rows"][number];

export function useReport(path: string, params: Record<string, string>, enabled = true) {
  const query = new URLSearchParams(params).toString();
  return useQuery({
    queryKey: ["insights", path, query],
    queryFn: () => api<Report>("GET", `${path}?${query}`),
    enabled,
  });
}

/** The running month's expected end (080); `path` is the scope's analytics address. */
export function useLookAhead(path: string, params: Record<string, string>, enabled: boolean) {
  const query = new URLSearchParams(params).toString();
  const url = `${path}look-ahead/${query ? `?${query}` : ""}`;
  return useQuery({ queryKey: ["insights", url], queryFn: () => api<LookAhead>("GET", url), enabled });
}

/** The one reader of the period in the URL, for both layouts (`lib/insights.ts:readPeriod`). */
export function usePeriodState(lastExpense?: string | null) {
  const [params, setParams] = useSearchParams();
  const today = localToday();
  const { period, invalid } = readPeriod(params, today, lastExpense);
  // Only the period keys change; anything else in the URL (054: an open panel) is kept.
  const setPeriod = (p: AnyPeriod) =>
    setParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        for (const k of ["view", "period", "from", "to", "panel"]) next.delete(k);
        for (const [k, v] of Object.entries(periodSearch(p))) next.set(k, v);
        return next;
      },
      { replace: true },
    );
  return { period, invalid, setPeriod, today };
}

/** The phone's period (`?view=month&period=2026-11`), so a drill-down and Back keep it. A range
 *  URL (desktop) shows the month of its start; `rangeNotice` says so on the page. */
export function usePeriod(lastExpense?: string | null): [Period, (p: Period) => void, string, boolean] {
  const { period: any, invalid, setPeriod, today } = usePeriodState(lastExpense);
  const { period, rangeNotice } = phonePeriod(any, invalid);
  return [period, setPeriod, today, rangeNotice];
}

export const periodQuery = (p: AnyPeriod) => new URLSearchParams(periodSearch(p)).toString();

export function usePrefs() {
  const [compare, setCompareState] = useState<Compare>(() => readPref(PREF_COMPARE, ["prev", "last_year"] as const, "prev"));
  const [trips, setTripsState] = useState<TripsMode>(() => readPref(PREF_TRIPS, ["lines", "spread"] as const, "lines"));
  const setCompare = (v: Compare) => {
    setCompareState(v);
    writePref(PREF_COMPARE, v);
  };
  const setTrips = (v: TripsMode) => {
    setTripsState(v);
    writePref(PREF_TRIPS, v);
  };
  return { compare, setCompare, trips, setTrips };
}

/**
 * Which scope Insights shows here (051), whose figures and which measure (063), and /me's state.
 * The URL wins over the remembered scope: person ids mean members in one scope and profiles in the
 * other, so a shared link must open in the scope it was made in. Every hook user reads the same
 * URL, so the page, its drill-downs and its panels always show the same person.
 */
export function useInsightsScope(group: GroupDetail, page?: InsightScope) {
  const me = useMe();
  const { options, needsMain } = insightScopes(me.data, group);
  const [saved, setSaved] = useState<string | null>(() => readPref(PREF_SCOPE, ["group", "home"] as const, "group"));
  const [params, setParams] = useSearchParams();
  const scope: InsightScope = chooseScope(page ?? params.get("scope") ?? saved, options);
  const mainGroupId = me.data?.profile?.main_group_id ?? null;
  const homeOffered = options.includes("home");
  // Home's people are the main group's; inside it they are already here.
  const main = useQuery({
    queryKey: groupKey(String(mainGroupId)),
    queryFn: () => api<GroupDetail>("GET", `/groups/${mainGroupId}/`),
    enabled: homeOffered && mainGroupId !== null && mainGroupId !== group.id,
  });
  const homePeople = homeOffered ? peopleOf(mainGroupId === group.id ? group : main.data, "home") : [];
  const people = scope === "home" ? homePeople : peopleOf(group, "group");
  const { lens, unknown } = readLens(params, people);
  // Until Home's people are known the person in the URL cannot be told from an unknown one.
  const pending = me.isPending || (scope === "home" && main.isLoading);
  const write = (patch: Record<string, string | null>, replace = true) =>
    setParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        for (const [k, v] of Object.entries(patch)) {
          if (v === null) next.delete(k);
          else next.set(k, v);
        }
        return next;
      },
      { replace },
    );
  const change = (v: InsightScope) => {
    setSaved(v);
    writePref(PREF_SCOPE, v);
    const map = (key: string) => {
      const id = mapPerson(params.has(key) ? Number(params.get(key)) : null, v, group, homePeople);
      return id === null ? null : String(id);
    };
    const [a, b] = [map("a"), map("b")];
    // A pair is only carried over whole; an open panel belongs to the scope it was opened in.
    write({ scope: v, person: map("person"), a: a && b ? a : null, b: a && b ? b : null, panel: null });
  };
  // `scope` goes with the ids, so the link means the same person wherever it is opened.
  const setPerson = (id: number | null) => write({ person: id === null ? null : String(id), scope, panel: null });
  const setMeasure = (m: Measure) => write({ measure: m === "paid" ? m : null, scope, panel: null });
  const compareTab = params.get("tab") === "compare" && people.length > 1;
  const setTab = (compare: boolean) => write({ tab: compare ? "compare" : null, scope, panel: null }, false);
  return { me, pending, mainFailed: scope === "home" && main.isError ? main : null, options, needsMain, scope, change, mainGroupId, people, lens, unknown, setPerson, setMeasure, compareTab, setTab, write, params };
}

export type InsightsState = ReturnType<typeof useInsightsScope>;

/** The query a drill-down's Back link needs: the period plus who and what (063). */
export function backQuery(p: AnyPeriod, params: URLSearchParams): string {
  const next = new URLSearchParams(periodSearch(p));
  for (const k of LENS_KEYS) if (params.has(k)) next.set(k, params.get(k) as string);
  return next.toString();
}

export const isTripKey = (key: string) => key.startsWith("trip:");

export function categoryBars(rows: ReportRow[], base: string, query: string, range: { from: string; to: string }): Bar[] {
  return rows
    .filter((r) => r.cents > 0)
    .map((r) =>
      isTripKey(r.key)
        ? { key: r.key, label: r.label, cents: r.cents, tag: "trip", to: `${base}/insights/trip/${r.key.slice(5)}?${query}&from=${range.from}&to=${range.to}` }
        : { key: r.key, label: r.label, cents: r.cents, to: `${base}/insights/category/${r.key}?${query}` },
    );
}
