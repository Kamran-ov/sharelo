// Ticket 065: the year in review on the desktop: the year in one band, the months full width, then
// two columns. Same data and model as the phone (`pages/useYearReview.ts`).
import { useState } from "react";
import { Link, useOutletContext } from "react-router-dom";

import type { GroupDetail } from "../../api";
import ExportButton from "../../components/ExportButton";
import { ReviewCard, ReviewHeadline } from "../../components/ReviewSections";
import { Button } from "../../components/ui";
import { ReviewPeople, ReviewStates, YearPicker } from "../../components/YearReviewParts";
import { ScopeSwitch } from "../../pages/Insights";
import { useYearReview } from "../../pages/useYearReview";
import YearReviewShare from "../../pages/YearReviewShare";
import SidePanel from "../ui/SidePanel";

export default function DesktopYearReview() {
  const group = useOutletContext<GroupDetail>();
  const review = useYearReview(group);
  const [sharing, setSharing] = useState(false);
  const { state, model, context } = review;
  return (
    <div data-desktop-screen="year-review" className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex min-w-0 flex-col">
          <h1 className="font-heading text-2xl font-semibold">Year in review</h1>
          <span className="break-words text-sm text-muted">
            {context.name} ·{" "}
            <Link to={review.back} className="font-semibold text-primary">
              Back to Insights
            </Link>
          </span>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          {state.options.length > 1 && (
            <div className="w-[200px]">
              <ScopeSwitch value={state.scope} onChange={state.change} />
            </div>
          )}
          <div className="w-[110px]">
            <YearPicker review={review} />
          </div>
          <ExportButton label="Export table" source={review.source} what={`Every table of ${review.year}, with all amounts`} disabled={!model?.sections.length} />
          <Button variant="primary" disabled={!model?.sections.length} onClick={() => setSharing(true)}>
            Share
          </Button>
        </div>
      </div>
      <div className="max-w-[480px] space-y-2">
        <ReviewPeople state={state} />
      </div>
      <ReviewStates review={review}>
        {() =>
          model && (
            <>
              <ReviewHeadline model={model} />
              <div className="grid grid-cols-2 items-start gap-4">
                {model.sections.map((s) => (
                  <ReviewCard key={s.key} section={s} wide className={s.kind === "columns" ? "col-span-2" : ""} />
                ))}
              </div>
            </>
          )
        }
      </ReviewStates>
      {sharing && review.review.data && (
        <SidePanel title="Share the year" onClose={() => setSharing(false)}>
          <YearReviewShare report={review.review.data} context={context} />
        </SidePanel>
      )}
    </div>
  );
}
