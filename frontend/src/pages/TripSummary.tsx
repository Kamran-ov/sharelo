// Ticket 082: what a finished trip cost, on the phone, one column in reading order.
import { useState } from "react";
import { Link, useOutletContext } from "react-router-dom";

import type { GroupDetail } from "../api";
import Icon from "../components/Icon";
import { ReviewCard, ReviewHeadline } from "../components/ReviewSections";
import Sheet from "../components/Sheet";
import { OnlyHere, SummaryStates, TripShare, useTripSummary } from "../components/TripSummaryParts";
import { Button } from "../components/ui";

export default function TripSummary() {
  const group = useOutletContext<GroupDetail>();
  const summary = useTripSummary(group);
  const [sharing, setSharing] = useState(false);
  return (
    <section className="space-y-3.5 px-5 pb-6" aria-label="Trip summary">
      <div className="flex items-center gap-1">
        <Link to={`/g/${group.id}/expenses`} aria-label="Back to expenses" className="-ml-3 flex size-11 shrink-0 items-center justify-center text-ink">
          <Icon name="chevronLeft" size={22} />
        </Link>
        <h2 className="font-heading text-xl font-semibold">Trip summary</h2>
      </div>
      <SummaryStates group={group} summary={summary}>
        {(report, model) => (
          <>
            <ReviewHeadline model={model} />
            {model.sections.map((s) => (
              <ReviewCard key={s.key} section={s} />
            ))}
            <Button variant="primary" className="w-full" onClick={() => setSharing(true)}>
              Share
            </Button>
            <OnlyHere group={group} report={report} />
            {sharing && (
              <Sheet title="Share the trip" onClose={() => setSharing(false)}>
                <TripShare group={group} report={report} />
              </Sheet>
            )}
          </>
        )}
      </SummaryStates>
    </section>
  );
}
