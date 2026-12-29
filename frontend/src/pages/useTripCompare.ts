// Ticket 082: the viewer's trips next to each other, for both layouts. The sort is in the URL.
import { useQuery } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";

import { api } from "../api";
import { useToday } from "../components/useToday";
import { isFinished } from "../lib/trip";
import { COMPARE_PATH, NEWEST, readTripSort, sortTrips, tripSortParam, type TripCompare, type TripSort } from "../lib/tripSummary";

export function useTripCompare() {
  const today = useToday();
  const [params, setParams] = useSearchParams();
  const sort = readTripSort(params);
  const query = useQuery({ queryKey: ["trips", "compare"], queryFn: () => api<TripCompare>("GET", COMPARE_PATH), retry: false });
  const trips = query.data?.trips ?? [];
  const done = trips.filter((t) => isFinished(t.finished_from, today));
  const setSort = (next: TripSort | null) => setParams(next === null || tripSortParam(next) === tripSortParam(NEWEST) ? {} : { sort: tripSortParam(next) }, { replace: true });
  return {
    query,
    sort,
    setSort,
    currency: query.data?.currency ?? "",
    rows: sortTrips(done, sort),
    /** Averages of days that have not happened would be wrong, so these are only named. */
    open: trips.filter((t) => !done.includes(t)),
  };
}
