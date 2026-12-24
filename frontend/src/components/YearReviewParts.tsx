// Ticket 065: pieces both layouts of the year in review use.
import type { ReactNode } from "react";
import { Link } from "react-router-dom";

import type { InsightsState } from "../pages/useInsightsData";
import type { YearReviewState } from "../pages/useYearReview";
import { lensQuery } from "../lib/people";
import type { AnyPeriod } from "../lib/insights";
import Icon from "./Icon";
import { PersonFilter, UnknownPerson } from "./PersonFilter";
import { LoadFailure, LoadingBlock, INPUT } from "./ui";

/** The way in, under the Insights header. Paid is not part of the review, so it is not carried. */
export function YearReviewLink({ groupId, state, period }: { groupId: number; state: InsightsState; period: AnyPeriod }) {
  const year = period.kind === "year" ? `&year=${period.year}` : "";
  return (
    <Link
      to={`/g/${groupId}/insights/year?scope=${state.scope}${year}${lensQuery({ person: state.lens.person, measure: "spent" })}`}
      className="flex min-h-11 items-center justify-between gap-3 rounded-card border border-line bg-highlight-soft px-4 py-2 text-md font-semibold text-primary"
      data-testid="year-review-link"
    >
      Year in review
      <Icon name="chevronRight" size={20} />
    </Link>
  );
}

export function YearPicker({ review }: { review: YearReviewState }) {
  const years = review.review.data?.years ?? [];
  const { year } = review;
  if (year === null) return null;
  // A year from an old link stays selectable although nothing is recorded in it.
  const options = years.includes(year) ? years : [...years, year].sort((a, b) => a - b);
  return (
    <select aria-label="Year" className={INPUT} value={year} onChange={(e) => review.setYear(Number(e.target.value))}>
      {[...options].reverse().map((y) => (
        <option key={y} value={y}>
          {y}
        </option>
      ))}
    </select>
  );
}

export function ReviewPeople({ state }: { state: InsightsState }) {
  return (
    <>
      <PersonFilter people={state.people} lens={state.lens} onPerson={state.setPerson} />
      {state.unknown && <UnknownPerson />}
    </>
  );
}

/** Loading, failure, a group too short for a review, or the review. */
export function ReviewStates({ review, children }: { review: YearReviewState; children: () => ReactNode }) {
  const { state, review: query, tooShort } = review;
  if (state.mainFailed) return <LoadFailure label="insights" error={state.mainFailed.error} retrying={state.mainFailed.isFetching} onRetry={() => void state.mainFailed?.refetch()} />;
  if (tooShort) {
    return (
      <p className="rounded-card border border-line bg-card p-4 text-md" data-testid="review-too-short">
        A year in review needs a group whose expenses span more than 60 days.
      </p>
    );
  }
  if (query.isError) return <LoadFailure label="the year in review" error={query.error} retrying={query.isFetching} onRetry={() => void query.refetch()} />;
  if (query.isPending) return <LoadingBlock label="the year in review" />;
  return <>{children()}</>;
}
