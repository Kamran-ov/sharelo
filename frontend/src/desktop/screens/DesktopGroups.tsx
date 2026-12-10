import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";

import { type GroupDetail, type GroupKind, type GroupListRow } from "../../api";
import { useMe } from "../../auth";
import { GroupTags, SectionHeading, SectionToggle } from "../../components/groupList";
import { Amount, Button, ErrorText } from "../../components/ui";
import { hasFilters, KIND_LABEL, NO_FILTERS, openKey, organise, yearOptions, type GroupFilters, type Sort, type Status } from "../../lib/groupList";
import { formatMoney } from "../../lib/money";
import { signOut } from "../../lib/push";
import { NewGroupFields, useNewGroupForm, type Kind } from "../../pages/Groups";
import { GuestSignOutBody } from "../../pages/GuestSignOutSheet";
import { useGroupFilters, useGroupRows, useHideGroup, useSort, useStoredOpen } from "../../pages/useGroupList";
import DataTable, { type Column } from "../ui/DataTable";
import SidePanel from "../ui/SidePanel";

function NewGroupPanel({ hasMainGroup, onClose, onCreated }: { hasMainGroup: boolean; onClose: () => void; onCreated: (g: GroupDetail, kind: Kind) => void }) {
  const form = useNewGroupForm({ hasMainGroup, onClose, onCreated });
  return (
    <SidePanel title="New group" onClose={onClose}>
      <form className="space-y-4" aria-label="New group" onSubmit={form.submit}>
        <NewGroupFields form={form} />
        <div className="flex gap-3">
          <Button className="flex-1" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" variant="primary" className="flex-1" disabled={form.create.isPending}>
            Create group
          </Button>
        </div>
      </form>
    </SidePanel>
  );
}

/** My net in one group, from my side: the words carry the meaning, the colour only repeats it. */
export function MyBalance({ group }: { group: GroupListRow }) {
  const net = group.my_net_cents;
  if (group.is_solo || typeof net !== "number") return <span className="text-muted">—</span>;
  return (
    <Amount
      tone={net > 0 ? "owed" : net < 0 ? "owe" : "neutral"}
      label={net > 0 ? "you are owed" : net < 0 ? "you owe" : "settled up"}
      figure={net !== 0 ? formatMoney(Math.abs(net)) : undefined}
      className="text-sm"
      data-testid="my-balance"
    />
  );
}

const SELECT = "min-h-10 rounded-md border border-line bg-card px-2 text-sm text-ink";

function FilterRow({ rows, filters, onChange, sort, onSort }: { rows: GroupListRow[]; filters: GroupFilters; onChange: (f: GroupFilters) => void; sort: Sort; onSort: (s: Sort) => void }) {
  return (
    <div className="flex flex-wrap items-center gap-2" role="search" aria-label="Filter groups" data-testid="group-filter-row">
      <input
        type="search"
        aria-label="Search groups"
        placeholder="Search groups"
        className="min-h-10 w-64 rounded-md border border-line bg-card px-3 text-sm text-ink"
        value={filters.q}
        onChange={(e) => onChange({ ...filters, q: e.target.value })}
      />
      <select aria-label="Type" className={SELECT} value={filters.kind ?? ""} onChange={(e) => onChange({ ...filters, kind: (e.target.value || null) as GroupKind | null })}>
        <option value="">Any type</option>
        {(Object.keys(KIND_LABEL) as GroupKind[]).map((k) => (
          <option key={k} value={k}>
            {KIND_LABEL[k]}
          </option>
        ))}
      </select>
      <select aria-label="Year" className={SELECT} value={filters.year ?? ""} onChange={(e) => onChange({ ...filters, year: e.target.value ? Number(e.target.value) : null })}>
        <option value="">Any year</option>
        {yearOptions(rows).map((y) => (
          <option key={y} value={y}>
            {y}
          </option>
        ))}
      </select>
      <select aria-label="Status" className={SELECT} value={filters.status ?? ""} onChange={(e) => onChange({ ...filters, status: (e.target.value || null) as Status | null })}>
        <option value="">Any status</option>
        <option value="open">Open balance</option>
        <option value="settled">Settled</option>
      </select>
      <label className="flex min-h-10 items-center gap-2 text-sm">
        <input type="checkbox" className="size-4" checked={filters.personal} onChange={(e) => onChange({ ...filters, personal: e.target.checked })} />
        Has my personal expenses
      </label>
      {hasFilters(filters) && (
        <button type="button" className="min-h-10 px-2 text-sm text-muted underline" onClick={() => onChange(NO_FILTERS)}>
          Clear all
        </button>
      )}
      <label className="ml-auto flex items-center gap-2 text-sm text-muted">
        Sort
        <select aria-label="Sort groups" className={SELECT} value={sort} onChange={(e) => onSort(e.target.value as Sort)}>
          <option value="activity">Last activity</option>
          <option value="name">Name</option>
        </select>
      </label>
    </div>
  );
}

/**
 * The desktop Home landing (055 §2, 056): the main group first, then Active, Settled (collapsed)
 * and Hidden (collapsed) tables, one filter row above. The figures are the list API's (computed
 * per request on the server), never summed here: groups have different currencies.
 */
export default function DesktopGroups() {
  const { data: me } = useMe();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [panel, setPanel] = useState<"new" | "guest-sign-out" | null>(null);
  const groups = useGroupRows();
  const [filters, setFilters] = useGroupFilters();
  const [sort, setSort] = useSort();
  const [settledOpen, toggleSettled] = useStoredOpen(openKey("groups", "settled"));
  const [hiddenOpen, toggleHidden] = useStoredOpen(openKey("groups", "hidden"));
  const hide = useHideGroup();
  const logout = useMutation({
    // 033: forgets this device's push subscription first, so the next person here gets none of ours.
    mutationFn: signOut,
    onSuccess: () => {
      qc.clear();
      navigate("/login", { replace: true });
    },
  });
  const signedIn = me?.authenticated ?? false;
  const rows = groups.data ?? [];
  const parts = organise(rows, filters, sort);
  const profile = me?.profile ?? null;

  const action = (label: string, hidden: boolean): Column<GroupListRow> => ({
    id: "action",
    header: "Action",
    width: "7rem",
    align: "end",
    cell: (g) => (
      <Button
        className="min-h-8 px-3 text-sm"
        disabled={hide.isPending}
        onClick={(e) => {
          e.stopPropagation();
          hide.mutate({ id: g.id, hidden });
        }}
        onKeyDown={(e) => e.stopPropagation()}
        aria-label={`${label} ${g.name}`}
      >
        {label}
      </Button>
    ),
  });

  const columns: Column<GroupListRow>[] = [
    {
      id: "name",
      header: "Group",
      sortValue: (g) => g.name.toLocaleLowerCase(),
      cell: (g) => (
        <span className="flex min-w-0 flex-wrap items-center gap-1.5" data-testid="group-row" data-group={g.name} data-section={g.section}>
          <span className="break-words font-semibold">{g.name}</span>
          {/* the Type column carries the type */}
          <GroupTags g={g} type={false} />
        </span>
      ),
    },
    { id: "type", header: "Type", width: "6rem", cell: (g) => KIND_LABEL[g.kind], sortValue: (g) => g.kind },
    { id: "members", header: "Members", align: "end", width: "7rem", cell: (g) => <span data-testid="member-count">{g.member_count ?? "—"}</span>, sortValue: (g) => g.member_count ?? 0 },
    { id: "currency", header: "Currency", width: "7rem", cell: (g) => g.currency, sortValue: (g) => g.currency },
    { id: "balance", header: "My balance", align: "end", width: "13rem", cell: (g) => <MyBalance group={g} />, sortValue: (g) => (g.is_solo ? 0 : g.my_net_cents) },
    {
      id: "activity",
      header: "Last activity",
      width: "9rem",
      cell: (g) => <span className="whitespace-nowrap tabular-nums">{g.last_activity ?? "—"}</span>,
      sortValue: (g) => g.last_activity ?? "",
    },
  ];
  const table = (label: string, list: GroupListRow[], extra?: Column<GroupListRow>) => (
    <DataTable
      label={label}
      rows={list}
      rowKey={(g) => g.id}
      columns={extra ? [...columns, extra] : columns}
      onOpen={(g) => navigate(`/g/${g.id}/expenses`)}
      rowLabel={(g) => g.name}
    />
  );
  const nothing = !groups.isPending && !groups.isError && rows.length === 0;
  const noMatch = rows.length > 0 && parts.active.length + parts.settled.length + parts.hidden.length === 0 && hasFilters(filters); // load-state: rows are a finished answer; the table above shows loading and failure

  return (
    <section data-desktop-screen="groups" className="flex flex-col gap-4 pt-4 pb-6" aria-label="Groups">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="font-heading text-xl font-semibold">Groups</h1>
          <p className="text-sm text-muted">Balances are in each group's own currency.</p>
        </div>
        <div className="flex items-center gap-2">
          <Button
            className="min-h-10"
            disabled={logout.isPending}
            onClick={() => (me && !me.authenticated ? setPanel("guest-sign-out") : logout.mutate())}
          >
            {logout.isPending ? "Signing out…" : "Sign out"}
          </Button>
          {signedIn && me?.profile && (
            <Link to="/import" className="inline-flex min-h-10 items-center rounded-md border border-line bg-card px-4 font-medium" data-testid="groups-import">
              Import
            </Link>
          )}
          {signedIn && (
            <Button variant="primary" className="min-h-10" onClick={() => setPanel("new")}>
              New group
            </Button>
          )}
        </div>
      </div>
      {signedIn && me?.profile && groups.isSuccess && rows.length === 0 && (
        <div className="flex flex-wrap items-center gap-3 rounded-card border border-line bg-card p-4" data-testid="groups-empty">
          <p className="min-w-0 flex-1">No groups yet. Bring your history from Splitwise, or start a new group.</p>
          <Link to="/import" className="inline-flex min-h-10 items-center rounded-md bg-primary px-4 font-semibold text-on-primary" data-testid="groups-empty-import">
            Import from Splitwise
          </Link>
        </div>
      )}
      {logout.isError && <ErrorText>Could not sign out: {logout.error instanceof Error ? logout.error.message : "try again"}.</ErrorText>}
      {rows.length > 0 && <FilterRow rows={rows} filters={filters} onChange={setFilters} sort={sort} onSort={setSort} />}
      {(groups.isPending || groups.isError || nothing) && (
        <DataTable
          label="Groups"
          rows={[]}
          rowKey={(g: GroupListRow) => g.id}
          columns={columns}
          loading={groups.isPending}
          error={groups.error ?? undefined}
          onRetry={() => void groups.refetch()}
          emptyText={signedIn ? "No groups yet. New group starts one: a shared household, a trip, or just you." : "No groups in this session yet. Open a group link to join one."}
        />
      )}
      {parts.main.length > 0 && <div data-testid="main-group-block">{table("Main group", parts.main)}</div>}
      {parts.active.length > 0 && (
        <section className="space-y-2" aria-label="Active">
          <SectionHeading>Active</SectionHeading>
          {table("Active groups", parts.active)}
        </section>
      )}
      {parts.settled.length > 0 && (
        <section className="space-y-2" aria-label="Settled">
          <SectionToggle id="settled-table" label="Settled" count={parts.settled.length} open={settledOpen} onToggle={toggleSettled} />
          {settledOpen && <div id="settled-table">{table("Settled groups", parts.settled, profile ? action("Hide", true) : undefined)}</div>}
        </section>
      )}
      {parts.hidden.length > 0 && (
        <section className="space-y-2" aria-label="Hidden">
          <SectionToggle id="hidden-table" label="Hidden" count={parts.hidden.length} open={hiddenOpen} onToggle={toggleHidden} />
          {hiddenOpen && <div id="hidden-table">{table("Hidden groups", parts.hidden, action("Unhide", false))}</div>}
        </section>
      )}
      {hide.isError && <ErrorText>Could not save: {hide.error instanceof Error ? hide.error.message : "try again"}.</ErrorText>}
      {noMatch && (
        <p className="text-sm text-muted" data-testid="no-match">
          No groups match.{" "}
          <button type="button" className="underline" onClick={() => setFilters(NO_FILTERS)}>
            Clear all
          </button>
        </p>
      )}
      {panel === "new" && (
        <NewGroupPanel
          hasMainGroup={me?.profile?.main_group_id != null}
          onClose={() => setPanel(null)}
          onCreated={(g) => navigate(`/g/${g.id}/expenses`)}
        />
      )}
      {panel === "guest-sign-out" && (
        <SidePanel title="Sign out" onClose={() => setPanel(null)}>
          <GuestSignOutBody onClose={() => setPanel(null)} />
        </SidePanel>
      )}
    </section>
  );
}
