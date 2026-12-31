// Ticket 082: Compare trips on the desktop, one sortable table.
import { Link, useNavigate } from "react-router-dom";

import { LastKnown } from "../../components/Offline";
import { comparedMoney, COMPARE_PATH, NEWEST, SORT_LABEL, SORTS, type CompareRow, type SortId } from "../../lib/tripSummary";
import { datesOf, NO_TRIPS, OpenTrips } from "../../pages/TripCompare";
import { useTripCompare } from "../../pages/useTripCompare";
import DataTable, { type Column } from "../ui/DataTable";

export default function DesktopTripCompare() {
  const { query, rows, open, sort, setSort, currency } = useTripCompare();
  const navigate = useNavigate();
  const money = (t: CompareRow, field: "total_cents" | "per_person_day_cents") => {
    const { own, same } = comparedMoney(t, field, currency);
    return (
      <span className="whitespace-nowrap">
        {own}
        {same && <span className="block text-xs text-muted">{same}</span>}
      </span>
    );
  };
  const cells: Record<SortId, Pick<Column<CompareRow>, "cell" | "align" | "width">> = {
    trip: { cell: (t) => <span className="break-words font-semibold">{t.name}</span> },
    dates: { cell: datesOf, width: "14rem" },
    days: { cell: (t) => t.days ?? "–", align: "end", width: "6rem" },
    people: { cell: (t) => t.people_count, align: "end", width: "7rem" },
    total: { cell: (t) => money(t, "total_cents"), align: "end", width: "12rem" },
    perDay: { cell: (t) => money(t, "per_person_day_cents"), align: "end", width: "13rem" },
  };
  return (
    <section data-desktop-screen="trip-compare" className="flex flex-col gap-4 pb-6 pt-4" aria-label="Compare trips">
      <div>
        <h1 className="font-heading text-xl font-semibold">Compare trips</h1>
        <p className="text-sm text-muted">
          What everybody spent together, in each trip's own currency.{" "}
          <Link to="/groups" className="font-semibold text-primary">
            Back to groups
          </Link>
        </p>
      </div>
      <LastKnown groupId={null} reads={[COMPARE_PATH]} />
      <DataTable
        label="Trips"
        rows={rows}
        rowKey={(t) => t.group_id}
        rowLabel={(t) => t.name}
        // The rows come sorted: a missing amount stays last in both directions.
        columns={SORTS.map((id) => ({ id, header: SORT_LABEL[id], sortValue: () => 0, ...cells[id] }))}
        sort={sort}
        onSortChange={(s) => setSort(s === null ? NEWEST : { id: s.id as SortId, dir: s.dir })}
        onOpen={(t) => navigate(`/g/${t.group_id}/trip`)}
        loading={query.isPending}
        error={query.error ?? undefined}
        onRetry={() => void query.refetch()}
        emptyText={NO_TRIPS}
      />
      <OpenTrips trips={open} />
    </section>
  );
}
