// Ticket 065: the year in review on the phone, one column in reading order.
import { useState } from "react";
import { Link, useOutletContext } from "react-router-dom";

import type { GroupDetail } from "../api";
import ExportButton from "../components/ExportButton";
import Icon from "../components/Icon";
import { ReviewCard, ReviewHeadline } from "../components/ReviewSections";
import Sheet from "../components/Sheet";
import { Button } from "../components/ui";
import { ReviewPeople, ReviewStates, YearPicker } from "../components/YearReviewParts";
import { ScopeSwitch } from "./Insights";
import { useYearReview } from "./useYearReview";
import YearReviewShare from "./YearReviewShare";

export default function YearReview() {
  const group = useOutletContext<GroupDetail>();
  const review = useYearReview(group);
  const [sharing, setSharing] = useState(false);
  const { state, model, context } = review;
  return (
    <section className="space-y-3.5 px-5 pb-6" aria-label="Year in review">
      <div className="flex items-center gap-1">
        <Link to={review.back} aria-label="Back to Insights" className="-ml-3 flex size-11 shrink-0 items-center justify-center text-ink">
          <Icon name="chevronLeft" size={22} />
        </Link>
        <div className="flex min-w-0 flex-1 flex-col">
          <h2 className="font-heading text-xl font-semibold">Year in review</h2>
          <span className="break-words text-xs text-muted">{context.name}</span>
        </div>
        <div className="w-[96px] shrink-0">
          <YearPicker review={review} />
        </div>
      </div>
      {state.options.length > 1 && <ScopeSwitch value={state.scope} onChange={state.change} />}
      <ReviewPeople state={state} />
      <ReviewStates review={review}>
        {() =>
          model && (
            <>
              <ReviewHeadline model={model} />
              {model.sections.map((s) => (
                <ReviewCard key={s.key} section={s} />
              ))}
              {model.sections.length > 0 && (
                <div className="flex gap-3">
                  <Button variant="primary" className="flex-1" onClick={() => setSharing(true)}>
                    Share
                  </Button>
                  <ExportButton label="Export table" source={review.source} what={`Every table of ${review.year}, with all amounts`} />
                </div>
              )}
            </>
          )
        }
      </ReviewStates>
      {sharing && review.review.data && (
        <Sheet title="Share the year" onClose={() => setSharing(false)}>
          <YearReviewShare report={review.review.data} context={context} />
        </Sheet>
      )}
    </section>
  );
}
