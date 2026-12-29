// Ticket 081: "You can still spend 42 today", on top of a trip group, and the trip's settings card.
import { useState } from "react";
import { Link } from "react-router-dom";

import type { GroupDetail } from "../api";
import { useMe } from "../auth";
import { formatMoney } from "../lib/money";
import { advanceMeta, datesText, dayOf, facts, firstView, headline, isFinished, NO_ROW, subLines, tripPath, viewLabel, type Trip, type TripView } from "../lib/trip";
import { useTrip } from "../pages/useTrip";
import Icon from "./Icon";
import { LastKnown } from "./Offline";
import TripFinished, { LINK_BUTTON } from "./TripFinished";
import TripForm from "./TripForm";
import { Button, LoadFailure, QueryState, Segmented } from "./ui";
import { useToday } from "./useToday";

const LINE = "flex min-h-11 items-center justify-between gap-2 border-t border-line-subtle px-4 py-2 text-sm";

function Advance({ groupId, view }: { groupId: number; view: TripView }) {
  const [open, setOpen] = useState(false);
  const { cents, count, rows } = view.advance;
  if (count === 0) return null; // load-state: the caller has the answer
  return (
    <>
      <button type="button" className={`${LINE} w-full text-left`} aria-expanded={open} onClick={() => setOpen((v) => !v)}>
        <span className="flex items-center gap-1">
          Paid in advance
          <span className={`flex transition-transform ${open ? "rotate-90" : ""}`}>
            <Icon name="chevronRight" size={16} />
          </span>
        </span>
        <b className="tabular-nums" data-testid="trip-advance">
          {formatMoney(cents)}
        </b>
      </button>
      {open && (
        <ul className="bg-sunken pb-1" data-testid="trip-advance-rows">
          {rows.map((r) => (
            <li key={r.expense_id}>
              <Link to={`/g/${groupId}/expenses?q=${encodeURIComponent(r.description)}`} className="flex min-h-11 items-center justify-between gap-2 px-4 py-2 text-sm text-ink">
                <span className="flex min-w-0 flex-col">
                  <span className="break-words font-medium">{r.description}</span>
                  <span className="text-xs text-muted">{advanceMeta(r)}</span>
                </span>
                <span className="shrink-0 tabular-nums">{formatMoney(r.cents)}</span>
              </Link>
            </li>
          ))}
          <li className="px-4 py-2 text-xs text-muted">
            {count > rows.length ? `The ${rows.length} largest of ${count}. ` : ""}
            Not right? Open the expense and choose “Count per day”.
          </li>
        </ul>
      )}
    </>
  );
}

function Figures({ group, trip, today, onEdit }: { group: GroupDetail; trip: Trip; today: string; onEdit: (() => void) | null }) {
  const [picked, setPicked] = useState<number | null | undefined>(undefined);
  const view = trip.views.find((v) => v.person_id === picked) ?? firstView(trip);
  const day = view && dayOf(view, today);
  if (!view || day?.phase === "after") return null;
  const head = day && headline(day, trip.currency);
  // Somebody else's budget is theirs to set.
  const canSet = onEdit !== null && !view.budget && (view.mine || view.person_id === null);
  return (
    <section aria-label="Trip" className="mb-3 mt-1 min-w-0 overflow-hidden rounded-card border border-line bg-card lg:mb-0" data-testid="trip-card" data-phase={day?.phase} data-state={day?.state ?? undefined}>
      <div className="flex items-center justify-between gap-2 px-4 pt-3">
        <h2 className="font-heading text-md font-semibold">{day?.phase === "before" ? "Before the trip" : "Today"}</h2>
        {onEdit && (
          <button type="button" className="min-h-11 text-sm font-semibold text-primary" onClick={onEdit}>
            Edit trip
          </button>
        )}
      </div>
      {trip.views.length > 1 && (
        <div className="px-4 pb-2">
          <Segmented label="Whose budget" options={trip.views.map((v) => ({ value: v.person_id ?? 0, label: viewLabel(v) }))} value={view.person_id ?? 0} onChange={(id) => setPicked(id === 0 ? null : id)} />
        </div>
      )}
      {!day || !head ? (
        <p className="px-4 pb-4 text-sm text-muted" data-testid="trip-no-row">
          {NO_ROW}
        </p>
      ) : (
        <>
          <div className="px-4 pb-3" aria-live="polite">
            <p className={`flex items-start gap-2 break-words font-heading text-xl font-semibold ${head.over ? "text-danger" : ""}`} data-testid="trip-headline">
              {head.over && (
                <span className="mt-1 shrink-0">
                  <Icon name="over" size={20} />
                </span>
              )}
              <span className="min-w-0">{head.text}</span>
            </p>
            {subLines(day).map((line) => (
              <p key={line} className="text-sm text-muted" data-testid="trip-line">
                {line}
              </p>
            ))}
            {day.phase === "open" && view.budget && <p className="text-sm text-muted">Set the last day to see what you can spend each day.</p>}
            {day.phase === "none" && <p className="text-sm text-muted">Set the dates to see what you can spend each day.</p>}
          </div>
          <Advance key={view.person_id ?? 0} groupId={group.id} view={view} />
          {/* Side by side on the desktop, so that the table below stays in sight. */}
          <div className="lg:grid lg:grid-cols-3">
            {facts(view, day).map((f) => (
              <div key={f.key} className={LINE}>
                <span className="min-w-0">
                  {f.label}
                  {f.note && <span className="block text-xs text-muted">{f.note}</span>}
                </span>
                <b className="shrink-0 tabular-nums" data-testid={`trip-${f.key}`}>
                  {f.value}
                </b>
              </div>
            ))}
          </div>
        </>
      )}
      {canSet && (
        <div className="border-t border-line-subtle p-3">
          <Button className="w-full lg:w-auto" onClick={onEdit}>
            Set a budget
          </Button>
        </div>
      )}
      <LastKnown className="px-4 pb-3" groupId={group.id} reads={[tripPath(group.id)]} />
    </section>
  );
}

/** On top of the group's expenses. While the trip is not over: nothing at all without dates and budgets. */
export function TripCard({ group }: { group: GroupDetail }) {
  const query = useTrip(group);
  const { data: me } = useMe();
  const today = useToday();
  const [editing, setEditing] = useState(false);
  if (group.kind !== "trip") return null;
  if (query.isError && !query.data)
    return group.trip_start ? <LoadFailure className="mt-1" label="the trip" error={query.error} retrying={query.isFetching} onRetry={() => void query.refetch()} /> : null;
  if (!query.data) return null;
  const onEdit = me?.profile ? () => setEditing(true) : null;
  return (
    <>
      {isFinished(query.data.finished_from, today) ? (
        <TripFinished group={group} trip={query.data} onEdit={onEdit} />
      ) : (
        <Figures group={group} trip={query.data} today={today} onEdit={onEdit} />
      )}
      {editing && <TripForm group={group} trip={query.data} onClose={() => setEditing(false)} />}
    </>
  );
}

/** In the group's settings, for trips only. */
export function TripSettingsCard({ group }: { group: GroupDetail }) {
  const query = useTrip(group);
  const { data: me } = useMe();
  const today = useToday();
  const [editing, setEditing] = useState(false);
  if (group.kind !== "trip") return null;
  return (
    <QueryState query={query} label="the trip">
      {(trip) => (
        <div className="space-y-3 rounded-card border border-line bg-card p-4" data-testid="trip-settings">
          <h2 className="font-heading text-lg font-semibold">Trip</h2>
          <p className="text-md">{datesText(trip)}</p>
          {trip.views
            .filter((v) => v.budget)
            .map((v) => (
              <p key={v.person_id ?? 0} className="text-sm text-muted">
                Budget, {viewLabel(v)}: {formatMoney(v.budget?.amount_cents ?? 0)} {trip.currency}
              </p>
            ))}
          {isFinished(trip.finished_from, today) && (
            <Link to={`/g/${group.id}/trip`} className={`${LINK_BUTTON} w-full`}>
              Trip summary
            </Link>
          )}
          {me?.profile ? (
            <Button className="w-full" onClick={() => setEditing(true)}>
              Set dates and budget
            </Button>
          ) : (
            <p className="text-sm text-muted">Sign in with an account to change this.</p>
          )}
          {editing && <TripForm group={group} trip={trip} onClose={() => setEditing(false)} />}
        </div>
      )}
    </QueryState>
  );
}
