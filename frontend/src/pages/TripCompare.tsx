// Ticket 082: Compare trips on the phone: one block per trip, because six columns do not fit.
import { Link } from "react-router-dom";

import Icon from "../components/Icon";
import { LastKnown } from "../components/Offline";
import { INPUT, QueryState } from "../components/ui";
import { COMPARE_PATH, comparedMoney, rangeText, SORT_LABEL, SORTS, type CompareRow, type SortId } from "../lib/tripSummary";
import { useTripCompare } from "./useTripCompare";

export function OpenTrips({ trips }: { trips: CompareRow[] }) {
  return trips.length > 0 ? (
    <p className="break-words text-sm text-muted" data-testid="trips-open">
      Not finished yet: {trips.map((t) => t.name).join(", ")}
    </p>
  ) : null;
}

export const NO_TRIPS = "No finished trips yet.";
export const datesOf = (t: CompareRow) => (t.first && t.last ? rangeText(t.first, t.last) : "–");

function Money({ label, row, field, currency }: { label: string; row: CompareRow; field: "total_cents" | "per_person_day_cents"; currency: string }) {
  const { own, same } = comparedMoney(row, field, currency);
  return (
    <div className="flex items-baseline justify-between gap-3">
      <dt className="text-sm text-muted">{label}</dt>
      <dd className="text-right tabular-nums">
        <b>{own}</b>
        {same && <span className="block text-xs text-muted">{same}</span>}
      </dd>
    </div>
  );
}

export default function TripCompare() {
  const { query, rows, open, sort, setSort, currency } = useTripCompare();
  return (
    <main className="space-y-4 px-5 pb-8 pt-5" aria-label="Compare trips">
      <div className="flex items-center gap-1">
        <Link to="/groups" aria-label="Back to groups" className="-ml-3 flex size-11 shrink-0 items-center justify-center text-ink">
          <Icon name="chevronLeft" size={22} />
        </Link>
        <h1 className="font-heading text-xl font-semibold">Compare trips</h1>
      </div>
      <LastKnown groupId={null} reads={[COMPARE_PATH]} />
      <QueryState query={query} label="your trips">
        {() => (
          <>
            {rows.length > 1 && (
              <div className="flex items-end gap-2">
                <label className="min-w-0 flex-1 text-sm text-muted">
                  Sort by
                  <select className={`${INPUT} mt-1`} value={sort.id} onChange={(e) => setSort({ ...sort, id: e.target.value as SortId })}>
                    {SORTS.map((id) => (
                      <option key={id} value={id}>
                        {SORT_LABEL[id]}
                      </option>
                    ))}
                  </select>
                </label>
                <button
                  type="button"
                  aria-label={sort.dir === "desc" ? "Descending" : "Ascending"}
                  className="flex size-11 shrink-0 items-center justify-center rounded-md border border-line bg-card"
                  onClick={() => setSort({ ...sort, dir: sort.dir === "desc" ? "asc" : "desc" })}
                >
                  <Icon name={sort.dir === "desc" ? "arrowDown" : "arrowUp"} />
                </button>
              </div>
            )}
            {rows.length > 0 ? (
              <ul className="space-y-3">
                {rows.map((t) => (
                  <li key={t.group_id} data-testid="trip-row" data-trip={t.name}>
                    <Link to={`/g/${t.group_id}/trip`} className="block space-y-2 rounded-card border border-line bg-card p-4">
                      <span className="block break-words font-heading text-lg font-semibold">{t.name}</span>
                      <span className="block text-sm text-muted">
                        {datesOf(t)} · {t.days} {t.days === 1 ? "day" : "days"} · {t.people_count} {t.people_count === 1 ? "person" : "people"}
                      </span>
                      <dl className="space-y-1">
                        <Money label="Total" row={t} field="total_cents" currency={currency} />
                        <Money label="Per person per day" row={t} field="per_person_day_cents" currency={currency} />
                      </dl>
                    </Link>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-md">{NO_TRIPS}</p>
            )}
            <OpenTrips trips={open} />
          </>
        )}
      </QueryState>
    </main>
  );
}
