// Ticket 082: a finished trip's summary on the desktop: the trip in one band, then two columns. Same
// data and model as the phone (`components/TripSummaryParts.tsx`).
import { useState } from "react";
import { Link, useOutletContext } from "react-router-dom";

import type { GroupDetail } from "../../api";
import { ReviewCard, ReviewHeadline } from "../../components/ReviewSections";
import { OnlyHere, SummaryStates, TripShare, useTripSummary } from "../../components/TripSummaryParts";
import { Button } from "../../components/ui";
import SidePanel from "../ui/SidePanel";

export default function DesktopTripSummary() {
  const group = useOutletContext<GroupDetail>();
  const summary = useTripSummary(group);
  const [sharing, setSharing] = useState(false);
  return (
    <div data-desktop-screen="trip-summary" className="space-y-4 pb-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex min-w-0 flex-col">
          <h1 className="font-heading text-2xl font-semibold">Trip summary</h1>
          <span className="break-words text-sm text-muted">
            {group.name} ·{" "}
            <Link to={`/g/${group.id}/expenses`} className="font-semibold text-primary">
              Back to expenses
            </Link>
          </span>
        </div>
        <Button variant="primary" disabled={!summary.model} onClick={() => setSharing(true)}>
          Share
        </Button>
      </div>
      <SummaryStates group={group} summary={summary}>
        {(report, model) => (
          <>
            <ReviewHeadline model={model} />
            <OnlyHere group={group} report={report} />
            <div className="grid grid-cols-2 items-start gap-4">
              {model.sections.map((s) => (
                <ReviewCard key={s.key} section={s} wide />
              ))}
            </div>
            {sharing && (
              <SidePanel title="Share the trip" onClose={() => setSharing(false)}>
                <TripShare group={group} report={report} />
              </SidePanel>
            )}
          </>
        )}
      </SummaryStates>
    </div>
  );
}
