import type { GroupKind } from "../api";
import Sheet from "../components/Sheet";
import { Button, Chip, INPUT } from "../components/ui";
import { KIND_LABEL, NO_FILTERS, type GroupFilters, type Status } from "../lib/groupList";

const KINDS = Object.keys(KIND_LABEL) as GroupKind[];
const STATUS: [Status, string][] = [
  ["open", "Open balance"],
  ["settled", "Settled"],
];

/** The phone filter sheet of the groups list (056): changes apply at once, the list behind it
 *  follows; "Show N groups" only closes it. */
export default function GroupFilterSheet({
  filters,
  years,
  shown,
  onChange,
  onClose,
}: {
  filters: GroupFilters;
  years: number[];
  shown: number;
  onChange: (f: GroupFilters) => void;
  onClose: () => void;
}) {
  return (
    <Sheet title="Filter groups" onClose={onClose}>
      <div className="space-y-5">
        <fieldset className="space-y-2">
          <legend className="text-sm text-muted">Type</legend>
          <div className="flex flex-wrap gap-2">
            {KINDS.map((k) => (
              <Chip key={k} selected={filters.kind === k} onClick={() => onChange({ ...filters, kind: filters.kind === k ? null : k })}>
                {KIND_LABEL[k]}
              </Chip>
            ))}
          </div>
        </fieldset>
        <label className="block">
          <span className="text-sm text-muted">Year</span>
          <select
            className={`${INPUT} mt-1.5`}
            value={filters.year ?? ""}
            onChange={(e) => onChange({ ...filters, year: e.target.value ? Number(e.target.value) : null })}
          >
            <option value="">Any year</option>
            {years.map((y) => (
              <option key={y} value={y}>
                {y}
              </option>
            ))}
          </select>
        </label>
        <fieldset className="space-y-2">
          <legend className="text-sm text-muted">Status</legend>
          <div className="flex flex-wrap gap-2">
            {STATUS.map(([value, label]) => (
              <Chip key={value} selected={filters.status === value} onClick={() => onChange({ ...filters, status: filters.status === value ? null : value })}>
                {label}
              </Chip>
            ))}
          </div>
        </fieldset>
        <label className="flex min-h-11 items-center gap-3">
          <input type="checkbox" className="size-5" checked={filters.personal} onChange={(e) => onChange({ ...filters, personal: e.target.checked })} />
          <span>Has my personal expenses</span>
        </label>
        <div className="flex gap-3">
          <Button className="flex-1" onClick={() => onChange(NO_FILTERS)}>
            Clear all
          </Button>
          <Button variant="primary" className="flex-1" onClick={onClose}>
            Show {shown} {shown === 1 ? "group" : "groups"}
          </Button>
        </div>
      </div>
    </Sheet>
  );
}
