// Ticket 082: "Trip finished", in the place of the card "Today" from the day after the trip.
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";

import { api, type Balances, type GroupDetail } from "../api";
import { useMe } from "../auth";
import { dismissFinished, finishedDismissed, type Trip } from "../lib/trip";
import Icon from "./Icon";
import { Button } from "./ui";

export const LINK_BUTTON = "inline-flex min-h-11 items-center justify-center rounded-md border border-line bg-card px-4 font-medium";
const LINK_PRIMARY = "inline-flex min-h-11 items-center justify-center rounded-md bg-primary px-4 font-semibold text-on-primary";

/** The way to Balances, or the good news. While the balances are not known, the way. */
export function SettleUp({ group }: { group: GroupDetail }) {
  const balances = useQuery({
    queryKey: ["balances", group.id],
    queryFn: () => api<Balances>("GET", `/groups/${group.id}/balances/`),
    retry: false,
    enabled: !group.is_solo,
  });
  if (group.is_solo) return null;
  if (balances.isSuccess && balances.data.transfers.length === 0)
    return (
      <p className="flex min-h-11 items-center text-sm font-medium text-owed" data-testid="trip-settled">
        Everyone is settled
      </p>
    );
  return (
    <Link to={`/g/${group.id}/balances`} className={LINK_BUTTON}>
      Settle up
    </Link>
  );
}

export default function TripFinished({ group, trip, onEdit }: { group: GroupDetail; trip: Trip; onEdit: (() => void) | null }) {
  const navigate = useNavigate();
  const profileId = useMe().data?.profile?.id ?? null;
  const from = trip.finished_from ?? "";
  const [closed, setClosed] = useState<string | null>(null);
  if (closed === from || finishedDismissed(profileId, group.id, from)) return null;
  const dismiss = () => {
    dismissFinished(profileId, group.id, from);
    setClosed(from);
  };
  return (
    <section aria-label="Trip finished" className="mb-3 mt-1 min-w-0 rounded-card border border-line bg-card px-4 pb-4 pt-2 lg:mb-0" data-testid="trip-finished">
      <div className="flex items-center justify-between gap-2">
        <h2 className="font-heading text-xl font-semibold">Trip finished</h2>
        <button type="button" aria-label="Dismiss" className="-mr-3 flex size-11 shrink-0 items-center justify-center text-muted" onClick={dismiss}>
          <Icon name="close" size={18} />
        </button>
      </div>
      {!trip.end_date && (
        <p className="mb-3 text-sm text-muted">
          The last expense was 14 days ago or more.{" "}
          {onEdit && (
            <button type="button" className="min-h-11 font-semibold text-primary" onClick={onEdit}>
              Set the last day
            </button>
          )}
        </p>
      )}
      <div className="flex flex-wrap items-center gap-2">
        <Link to={`/g/${group.id}/trip`} className={LINK_PRIMARY}>
          Trip summary
        </Link>
        <SettleUp group={group} />
        {/* As the home-screen shortcut (069): the page, or on the desktop its frame, opens the form. */}
        <Button className="min-h-11" onClick={() => navigate(`/g/${group.id}/expenses`, { state: { addExpense: true } })}>
          Add missing expenses
        </Button>
      </div>
    </section>
  );
}
