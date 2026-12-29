// Ticket 082: the pieces both layouts of a trip's summary use. The figures are a `ReviewModel` and
// nothing else, so the page, the image and the print view cannot say different things.
import { useQuery } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import { Link } from "react-router-dom";

import { api, type GroupDetail } from "../api";
import { useMe } from "../auth";
import { useIsDesktop } from "../desktop/useIsDesktop";
import { isFinished } from "../lib/trip";
import { fullDay, insightsLink, personalBudgets, summaryContext, summaryModel, summaryPath, type TripSummary } from "../lib/tripSummary";
import type { ReviewModel } from "../lib/yearReview";
import { tripKey, useTrip } from "../pages/useTrip";
import { LastKnown } from "./Offline";
import ReviewExport from "./ReviewExport";
import { LINK_BUTTON, SettleUp } from "./TripFinished";
import TripForm from "./TripForm";
import { Button, Card, QueryState, Segmented } from "./ui";
import { useToday } from "./useToday";

export function useTripSummary(group: GroupDetail) {
  const today = useToday();
  // Under the trip's key, so a saved expense or another date renews it.
  const query = useQuery({ queryKey: [...tripKey(group.id), "summary"], queryFn: () => api<TripSummary>("GET", summaryPath(group.id)), retry: false });
  const report = query.data;
  const ready = report !== undefined && isFinished(report.finished_from, today) && report.expense_count > 0;
  const model = ready ? summaryModel(report, summaryContext(group), { amounts: true, names: true }) : null;
  return { query, today, model };
}

/** Days that have not happened would make every average wrong, so there are no figures yet. */
function NotYet({ group, report }: { group: GroupDetail; report: TripSummary }) {
  const trip = useTrip(group);
  const { data: me } = useMe();
  const [editing, setEditing] = useState(false);
  return (
    <Card className="space-y-3 p-4" data-testid="summary-not-yet">
      <p className="text-md">{report.finished_from ? `The summary comes on ${fullDay(report.finished_from)}.` : "Set the last day to get the summary."}</p>
      {me?.profile && trip.data && <Button onClick={() => setEditing(true)}>{report.end_date ? "Edit trip" : "Set the last day"}</Button>}
      {editing && trip.data && <TripForm group={group} trip={trip.data} onClose={() => setEditing(false)} />}
    </Card>
  );
}

/** Loading, failure, too early, nothing recorded, or the summary. */
export function SummaryStates({ group, summary, children }: { group: GroupDetail; summary: ReturnType<typeof useTripSummary>; children: (report: TripSummary, model: ReviewModel) => ReactNode }) {
  return (
    <>
      <LastKnown groupId={group.id} reads={[summaryPath(group.id)]} />
      <QueryState query={summary.query} label="the trip summary">
        {(report) => {
          if (!isFinished(report.finished_from, summary.today)) return <NotYet group={group} report={report} />;
          if (!summary.model) return <p className="text-md text-muted">Nothing was recorded for this trip.</p>;
          return children(report, summary.model);
        }}
      </QueryState>
    </>
  );
}

/** What stays on the page: personal budgets are never in an image or a PDF. */
export function OnlyHere({ group, report }: { group: GroupDetail; report: TripSummary }) {
  const desktop = useIsDesktop();
  return (
    <>
      {personalBudgets(report).map((b) => (
        <Card key={b.key} className="p-4" data-testid="summary-own-budget">
          <h2 className="font-heading text-lg font-semibold">{b.label}</h2>
          <p className="break-words text-md tabular-nums">{b.text}</p>
          <p className="text-xs text-muted">Not in a shared image or PDF.</p>
        </Card>
      ))}
      <div className="flex flex-wrap items-center gap-2">
        <SettleUp group={group} />
        <Link to={insightsLink(group.id, report, desktop)} className={LINK_BUTTON}>
          See in Insights
        </Link>
        <Link to="/trips" className={LINK_BUTTON}>
          Compare with other trips
        </Link>
      </div>
    </>
  );
}

const SHOW = ["hide", "show"] as const;

/** Both choices start on hidden: showing is a deliberate tap (065). */
export function TripShare({ group, report }: { group: GroupDetail; report: TripSummary }) {
  const [amounts, setAmounts] = useState<(typeof SHOW)[number]>("hide");
  const [names, setNames] = useState<(typeof SHOW)[number]>("hide");
  const context = summaryContext(group);
  // Alone there is nobody else to hide, and the descriptions can stay.
  const alone = report.people.every((p) => p.person === context.me);
  const model = summaryModel(report, context, { amounts: amounts === "show", names: alone || names === "show" });
  return (
    <div className="space-y-4">
      <Segmented
        label="Amounts"
        options={[
          { value: "hide", label: "Only percentages" },
          { value: "show", label: "With amounts" },
        ]}
        value={amounts}
        onChange={setAmounts}
      />
      {amounts === "hide" && <p className="text-sm text-muted">Someone who knows one of the amounts could work out the others.</p>}
      {!alone && (
        <>
          <Segmented
            label="Names"
            options={[
              { value: "hide", label: "Hide other names" },
              { value: "show", label: "Show names" },
            ]}
            value={names}
            onChange={setNames}
          />
          {names === "hide" && <p className="text-sm text-muted">Others are “Person 1”, “Person 2”. The biggest expenses show their category.</p>}
        </>
      )}
      <p className="break-words text-sm" data-testid="share-title">
        Title: <b>{model.title}</b>
      </p>
      <ReviewExport model={model} />
    </div>
  );
}
