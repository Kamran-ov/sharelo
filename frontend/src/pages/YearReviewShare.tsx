// Ticket 065: what the "Share" sheet (phone) and side panel (desktop) hold. The choice is made
// before anything is drawn: the image and the print view get a model built without amounts.
import { useState } from "react";

import ReviewExport from "../components/ReviewExport";
import { segItem, SEG_TRACK } from "../components/ui";
import { reviewModel, type ReviewContext, type YearReview } from "../lib/yearReview";

export default function YearReviewShare({ report, context }: { report: YearReview; context: ReviewContext }) {
  const [amounts, setAmounts] = useState(false);
  return (
    <div className="space-y-4">
      <div role="group" aria-label="What to show" className={SEG_TRACK}>
        <button type="button" aria-pressed={!amounts} className={segItem(!amounts)} onClick={() => setAmounts(false)}>
          Only percentages
        </button>
        <button type="button" aria-pressed={amounts} className={segItem(amounts)} onClick={() => setAmounts(true)}>
          With amounts
        </button>
      </div>
      <p className="text-sm text-muted">
        {amounts ? "Every amount is in the image and the PDF." : "Percentages only. Someone who knows one of the amounts could work out the others."}
      </p>
      <ReviewExport model={reviewModel(report, context, { amounts })} />
    </div>
  );
}
