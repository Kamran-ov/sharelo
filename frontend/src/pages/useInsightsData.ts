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

/** Which scope Insights shows here (051): options, the remembered choice, and /me's state. */
export function useInsightsScope(group: GroupDetail) {
  const me = useMe();
  const { options, needsMain } = insightScopes(me.data, group);
  const [saved, setSaved] = useState<string | null>(() => readPref(PREF_SCOPE, ["group", "home"] as const, "group"));
  const scope: InsightScope = chooseScope(saved, options);
  const change = (v: InsightScope) => {
    setSaved(v);
    writePref(PREF_SCOPE, v);
  };
  return { me, options, needsMain, scope, change, mainGroupId: me.data?.profile?.main_group_id ?? null };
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
