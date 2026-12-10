import { Navigate, useParams, useSearchParams } from "react-router-dom";

import { localToday } from "../../lib/dates";
import { anyRange, readPeriod } from "../../lib/insights";
import { panelParam, type PanelKey } from "./InsightsPanel";

const ID = /^\d+$/;
const ISO = /^\d{4}-\d{2}-\d{2}$/;

/** The dashboard URL that shows the same drill-down: the period parameters kept, `panel` added. */
export function drillDownTarget(groupId: string, params: URLSearchParams, panel: PanelKey | null): string {
  const next = new URLSearchParams(params);
  next.delete("from");
  next.delete("to");
  next.delete("trips");
  if (params.get("view") === "range") {
    // a range view needs its own from/to back
    if (params.get("from")) next.set("from", params.get("from") as string);
    if (params.get("to")) next.set("to", params.get("to") as string);
  }
  if (panel) next.set("panel", panelParam(panel));
  const query = next.toString();
  return `/g/${groupId}/insights${query ? `?${query}` : ""}`;
}

/**
 * 055 §6: on desktop the phone drill-down URLs (`insights/category/:cat`, `insights/trip/:trip`)
 * open the dashboard with the matching side panel, so a deep link still lands on the same
 * figures. A malformed id opens the dashboard without a panel.
 */
export function CategoryDrillDownRedirect() {
  const { id = "", cat = "" } = useParams();
  const [params] = useSearchParams();
  const panel: PanelKey | null = ID.test(cat) ? { kind: "category", id: cat, child: null, trips: params.get("trips") === "spread" ? "spread" : "lines" } : null;
  return <Navigate to={drillDownTarget(id, params, panel)} replace />;
}

export function TripDrillDownRedirect() {
  const { id = "", trip = "" } = useParams();
  const [params] = useSearchParams();
  const fallback = anyRange(readPeriod(params, localToday()).period);
  const from = ISO.test(params.get("from") ?? "") ? (params.get("from") as string) : fallback.from;
  const to = ISO.test(params.get("to") ?? "") ? (params.get("to") as string) : fallback.to;
  const panel: PanelKey | null = ID.test(trip) ? { kind: "trip", id: trip, from, to } : null;
  return <Navigate to={drillDownTarget(id, params, panel)} replace />;
}
