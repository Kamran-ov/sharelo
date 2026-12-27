// Ticket 065: the year in review's data for both layouts. Scope and person are Insights' own (063),
// read from the URL; `year` joins them there, so a reload, Back and a shared link keep all three.
import { useQuery } from "@tanstack/react-query";

import { api, ApiError, type GroupDetail } from "../api";
import { periodSearch } from "../lib/insights";
import { reviewModel, type ReviewContext, type YearReview } from "../lib/yearReview";
import { useHomeIsSolo } from "./budgetQueries";
import { useInsightsScope } from "./useInsightsData";

const YEAR = /^\d{4}$/;

export function useYearReview(group: GroupDetail) {
  const state = useInsightsScope(group);
  const { scope, params, lens, people } = state;
  const homeIsSolo = useHomeIsSolo(group);
  const home = scope === "home";
  const asked = YEAR.test(params.get("year") ?? "") ? (params.get("year") as string) : null;
  const search = new URLSearchParams();
  if (asked) search.set("year", asked);
  if (lens.person) search.set("person", String(lens.person.id));
  const path = home ? "/home/analytics/year/" : `/groups/${group.id}/analytics/year/`;
  const review = useQuery({
    queryKey: ["insights", path, search.toString()],
    queryFn: () => api<YearReview>("GET", `${path}?${search.toString()}`),
    enabled: !state.pending && !state.mainFailed,
  });
  const context: ReviewContext = {
    name: home ? "Home" : group.name,
    home,
    person: lens.person?.label ?? null,
    solo: home ? homeIsSolo : people.length < 2,
  };
  const model = review.data ? reviewModel(review.data, context, { amounts: true }) : null;
  const setYear = (year: number) => state.write({ year: String(year), scope });
  const year = review.data?.year ?? (asked ? Number(asked) : null);
  const back = new URLSearchParams({ ...(year ? periodSearch({ kind: "year", year, month: 1 }) : {}), scope });
  if (lens.person) back.set("person", String(lens.person.id));
  const source = { route: path, query: search.toString() }; // 072
  const tooShort = review.error instanceof ApiError && review.error.code === "year_review_too_short";
  return { state, review, context, model, year, setYear, tooShort, source, back: `/g/${group.id}/insights?${back.toString()}` };
}

export type YearReviewState = ReturnType<typeof useYearReview>;
