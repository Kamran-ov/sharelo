import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate } from "react-router-dom";

import { api, type GroupDetail, type GroupListRow } from "../../api";
import { useMe } from "../../auth";
import { Amount, Button, ErrorText } from "../../components/ui";
import { formatMoney } from "../../lib/money";
import { signOut } from "../../lib/push";
import { NewGroupFields, useNewGroupForm, type Kind } from "../../pages/Groups";
import { GuestSignOutBody } from "../../pages/GuestSignOutSheet";
import DataTable, { type Column } from "../ui/DataTable";
import SidePanel from "../ui/SidePanel";

const MARK = "rounded-pill bg-sunken px-2 py-0.5 text-xs text-muted";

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

/**
 * The desktop Home landing (055 §2): every group in one sortable table with its members, currency,
 * my balance and last activity; "New group" in a side panel. The figures are the list API's
 * (computed per request on the server), never summed here: groups have different currencies.
 */
export default function DesktopGroups() {
  const { data: me } = useMe();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [panel, setPanel] = useState<"new" | "guest-sign-out" | null>(null);
  const groups = useQuery({ queryKey: ["groups"], queryFn: () => api<GroupListRow[]>("GET", "/groups/") });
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

  const columns: Column<GroupListRow>[] = [
    {
      id: "name",
      header: "Group",
      sortValue: (g) => g.name.toLocaleLowerCase(),
      cell: (g) => (
        <span className="flex min-w-0 flex-wrap items-center gap-1.5">
          <span className="break-words font-semibold">{g.name}</span>
          {g.is_main && <span className={MARK}>Home</span>}
          {g.is_solo && <span className={MARK}>just you</span>}
          {g.link_active === true && <span className={MARK}>linked to Home</span>}
        </span>
      ),
    },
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
          {signedIn && (
            <Button variant="primary" className="min-h-10" onClick={() => setPanel("new")}>
              New group
            </Button>
          )}
        </div>
      </div>
      {logout.isError && <ErrorText>Could not sign out: {logout.error instanceof Error ? logout.error.message : "try again"}.</ErrorText>}
      <DataTable
        label="Groups"
        rows={rows}
        rowKey={(g) => g.id}
        columns={columns}
        loading={groups.isPending}
        error={groups.error ?? undefined}
        onRetry={() => void groups.refetch()}
        emptyText={signedIn ? "No groups yet. New group starts one: a shared household, a trip, or just you." : "No groups in this session yet. Open a group link to join one."}
        onOpen={(g) => navigate(`/g/${g.id}/expenses`)}
        rowLabel={(g) => g.name}
      />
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
