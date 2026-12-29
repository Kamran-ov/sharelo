import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useState } from "react";
import { Navigate, useOutletContext } from "react-router-dom";

import { api, ApiError, type Balances as BalancesData, type GroupDetail, type SettlementRow, type Transfer } from "../../api";
import Icon from "../../components/Icon";
import { LastKnown } from "../../components/Offline";
import Pay from "../../components/Pay";
import Remind from "../../components/Remind";
import Toast from "../../components/Toast";
import { Amount, Button, ErrorText, type Tone } from "../../components/ui";
import { moveBadge, topCardText } from "../../lib/balances";
import { formatMoney } from "../../lib/money";
import { canPay, canRemind } from "../../lib/pay";
import { ShareSummaryContent } from "../../pages/ShareSheet";
import { useSettleFromElsewhere, type SettleDefaults } from "../../pages/useSettleForm";
import DataTable, { type Column } from "../ui/DataTable";
import Dialog from "../ui/Dialog";
import SidePanel from "../ui/SidePanel";
import { MoveToHomePanel, SettlePanel } from "./BalancePanels";

type Member = BalancesData["members"][number];
type Panel = { kind: "settle"; defaults: SettleDefaults } | { kind: "move" | "pay" | "remind"; transfer: Transfer } | { kind: "share" } | null;

const TONE: Record<"owed" | "owe" | "settled", Tone> = { owed: "owed", owe: "owe", settled: "neutral" };
const ACTION = "min-h-8 rounded-sm border border-line bg-card px-2 text-xs font-medium hover:bg-sunken disabled:opacity-50";
const errorText = (e: unknown) => (e instanceof ApiError ? e.detail || e.code : "Something went wrong");
const transferKey = (t: Transfer) => `${t.from_member}-${t.to_member}`;

/** A solo group (036) has nothing to settle: an old link or bookmark lands on Expenses. */
export default function DesktopBalances() {
  const group = useOutletContext<GroupDetail>();
  if (group.is_solo) return <Navigate to={`/g/${group.id}/expenses`} replace />;
  return <SharedBalances group={group} />;
}

/**
 * Balances on desktop (053 §6): who owes whom and the per-person balances side by side (stacked
 * when the main area is narrower than two panels), the history under them. Settle, Move to Home
 * and Share open in a side panel built on the phone sheets' hooks.
 */
function SharedBalances({ group }: { group: GroupDetail }) {
  const qc = useQueryClient();
  const base = `/groups/${group.id}`;
  const [panel, setPanel] = useState<Panel>(null);
  const [toast, setToast] = useState<{ id: number; message: string } | null>(null);
  const [deleting, setDeleting] = useState<SettlementRow | null>(null);
  const [deleteBusy, setDeleteBusy] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);

  const bal = useQuery({ queryKey: ["balances", group.id], queryFn: () => api<BalancesData>("GET", `${base}/balances/`) });
  const hist = useQuery({ queryKey: ["settlements", group.id], queryFn: () => api<SettlementRow[]>("GET", `${base}/settlements/`) });
  const name = (id: number) => group.members.find((m) => m.id === id)?.display_name ?? "?";
  const refresh = () => Promise.all([qc.invalidateQueries({ queryKey: ["balances", group.id] }), qc.invalidateQueries({ queryKey: ["settlements", group.id] })]);

  const undo = async () => {
    if (!toast) return;
    const { id } = toast;
    setToast(null);
    try {
      await api("DELETE", `${base}/settlements/${id}/`);
    } catch {
      setToast({ id, message: "Could not undo" });
      return;
    }
    await refresh();
  };
  const closeToast = useCallback(() => setToast(null), []);
  const closePanel = useCallback(() => setPanel(null), []);
  useSettleFromElsewhere((defaults) => setPanel({ kind: "settle", defaults }));

  const remove = async () => {
    if (!deleting) return;
    setDeleteBusy(true);
    setDeleteError(null);
    try {
      await api("DELETE", `${base}/settlements/${deleting.id}/`);
      await refresh();
      setDeleting(null);
    } catch (e) {
      setDeleteError(errorText(e));
    } finally {
      setDeleteBusy(false);
    }
  };

  const currency = bal.data?.currency ?? group.currency;
  const mine = bal.data?.members.find((m) => m.member_id === group.my_member_id);
  const card = topCardText(mine?.net ?? 0);

  const transferColumns: Column<Transfer>[] = [
    { id: "from", header: "From", cell: (t) => <span className="break-words">{name(t.from_member)}</span>, sortValue: (t) => name(t.from_member) },
    { id: "to", header: "To", cell: (t) => <span className="break-words">{name(t.to_member)}</span>, sortValue: (t) => name(t.to_member) },
    { id: "amount", header: "Amount", align: "end", cell: (t) => formatMoney(t.amount_cents), sortValue: (t) => t.amount_cents },
    { id: "currency", header: "Currency", cell: () => currency },
    {
      id: "actions",
      header: "Actions",
      cell: (t) => (
        <div className="flex flex-wrap gap-1 py-1" onClick={(e) => e.stopPropagation()}>
          {canPay(t, group.my_member_id) && (
            <button type="button" className={`${ACTION} border-primary text-primary`} aria-label={`Pay ${name(t.to_member)}`} onClick={() => setPanel({ kind: "pay", transfer: t })}>
              Pay
            </button>
          )}
          <button
            type="button"
            className={ACTION}
            aria-label={`Settle ${name(t.from_member)} to ${name(t.to_member)}`}
            onClick={() => setPanel({ kind: "settle", defaults: { from: t.from_member, to: t.to_member, cents: t.amount_cents } })}
          >
            Settle
          </button>
          {canRemind(t, group.my_member_id) && (
            <button type="button" className={ACTION} aria-label={`Remind ${name(t.from_member)}`} onClick={() => setPanel({ kind: "remind", transfer: t })}>
              Remind
            </button>
          )}
          {t.can_move_to_home && (
            <button type="button" className={ACTION} aria-label={`Move to Home ${name(t.from_member)} to ${name(t.to_member)}`} onClick={() => setPanel({ kind: "move", transfer: t })}>
              Move to Home
            </button>
          )}
        </div>
      ),
    },
  ];

  const memberColumns: Column<Member>[] = [
    { id: "name", header: "Name", cell: (m) => <span className="break-words font-medium">{name(m.member_id)}</span>, sortValue: (m) => name(m.member_id) },
    { id: "paid", header: "Paid", align: "end", cell: (m) => formatMoney(m.paid), sortValue: (m) => m.paid },
    { id: "owed", header: "Owed", align: "end", cell: (m) => formatMoney(m.owed_share), sortValue: (m) => m.owed_share },
    {
      id: "net",
      header: "Net",
      align: "end",
      sortValue: (m) => m.net,
      cell: (m) => (
        <Amount
          tone={m.net > 0 ? "owed" : m.net < 0 ? "owe" : "neutral"}
          label={m.net > 0 ? "is owed" : m.net < 0 ? "owes" : "settled"}
          figure={m.net !== 0 ? formatMoney(Math.abs(m.net)) : undefined}
          className="text-sm"
          data-testid="member-net"
        />
      ),
    },
  ];

  const historyColumns: Column<SettlementRow>[] = [
    { id: "date", header: "Date", width: "8rem", cell: (s) => <span className="whitespace-nowrap tabular-nums">{s.date}</span>, sortValue: (s) => s.date },
    { id: "from", header: "From", cell: (s) => <span className="break-words">{name(s.from_member)}</span>, sortValue: (s) => name(s.from_member) },
    { id: "to", header: "To", cell: (s) => <span className="break-words">{name(s.to_member)}</span>, sortValue: (s) => name(s.to_member) },
    { id: "amount", header: `Amount (${currency})`, align: "end", cell: (s) => formatMoney(s.amount_cents), sortValue: (s) => s.amount_cents },
    {
      id: "note",
      header: "Note",
      cell: (s) => {
        const badge = moveBadge(s, group.name);
        if (badge)
          return (
            <span className="rounded-pill bg-sunken px-2 py-0.5 text-xs font-medium text-muted" data-testid="move-badge">
              {badge}
            </span>
          );
        return <span className="break-words text-muted">{s.notes}</span>;
      },
    },
    {
      id: "actions",
      header: "Actions",
      cell: (s) =>
        // A twin pair (Move to Home) is refused by the server; the phone offers no delete either.
        s.twin === null || s.twin === undefined ? (
          <button
            type="button"
            className={`${ACTION} border-danger text-danger`}
            aria-label={`Delete payment of ${s.date}`}
            onClick={(e) => {
              e.stopPropagation();
              setDeleteError(null);
              setDeleting(s);
            }}
          >
            Delete
          </button>
        ) : null,
    },
  ];

  return (
    <section data-desktop-screen="balances" className="flex flex-col gap-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="font-heading text-xl font-semibold">Balances</h1>
          {bal.isSuccess && <Amount tone={TONE[card.tone]} label={card.text} className="font-heading text-lg" data-testid="top-card" />}
          <LastKnown className="-mx-1 mt-1" groupId={group.id} reads={[`/groups/${group.id}/balances/`]} />
        </div>
        <Button onClick={() => setPanel({ kind: "share" })}>
          <Icon name="share" size={18} />
          Share
        </Button>
      </div>

      <div className="flex flex-wrap gap-6">
        <div className="flex min-w-0 flex-1 basis-(--panel-width) flex-col gap-2">
          <h2 className="font-heading text-md font-semibold">Who owes whom</h2>
          <DataTable
            label="Who owes whom"
            rows={bal.data?.transfers ?? []}
            rowKey={transferKey}
            columns={transferColumns}
            loading={bal.isPending}
            error={bal.error}
            onRetry={() => void bal.refetch()}
            emptyText="Nothing to pay: everyone is settled."
            rowLabel={(t) => `${name(t.from_member)} pays ${name(t.to_member)}`}
          />
        </div>
        <div className="flex min-w-0 flex-1 basis-(--panel-width) flex-col gap-2">
          <h2 className="font-heading text-md font-semibold">Balances per person</h2>
          <DataTable
            label="Balances per person"
            rows={bal.data?.members ?? []}
            rowKey={(m) => m.member_id}
            columns={memberColumns}
            loading={bal.isPending}
            error={bal.error}
            onRetry={() => void bal.refetch()}
            emptyText="No members in this group yet."
            rowLabel={(m) => name(m.member_id)}
          />
        </div>
      </div>

      <div className="flex flex-col gap-2">
        <h2 className="font-heading text-md font-semibold">History</h2>
        <DataTable
          label="History"
          rows={hist.data ?? []}
          rowKey={(s) => s.id}
          columns={historyColumns}
          loading={hist.isPending}
          error={hist.error}
          onRetry={() => void hist.refetch()}
          emptyText="No settlements yet. A payment you record with Settle appears here."
          rowLabel={(s) => `${s.date} ${name(s.from_member)} to ${name(s.to_member)}`}
        />
      </div>

      {panel?.kind === "settle" && (
        <SettlePanel
          key={`${panel.defaults.from}-${panel.defaults.to}`}
          group={group}
          defaults={panel.defaults}
          onClose={closePanel}
          onSaved={(row) => {
            setPanel(null);
            setToast({ id: row.id, message: "Settled" });
          }}
        />
      )}
      {panel?.kind === "pay" && (
        <SidePanel key={`pay-${transferKey(panel.transfer)}`} title={`Pay ${name(panel.transfer.to_member)}`} onClose={closePanel}>
          <Pay
            group={group}
            transfer={panel.transfer}
            onClose={closePanel}
            onRecorded={(row) => {
              setPanel(null);
              setToast({ id: row.id, message: "Payment recorded" });
            }}
            onOther={(defaults) => setPanel({ kind: "settle", defaults })}
          />
        </SidePanel>
      )}
      {panel?.kind === "remind" && (
        <SidePanel key={`remind-${transferKey(panel.transfer)}`} title={`Remind ${name(panel.transfer.from_member)}`} onClose={closePanel}>
          <Remind group={group} transfer={panel.transfer} />
        </SidePanel>
      )}
      {panel?.kind === "move" && <MoveToHomePanel key={transferKey(panel.transfer)} group={group} transfer={panel.transfer} onClose={closePanel} onDone={closePanel} />}
      {panel?.kind === "share" && (
        <SidePanel title="Share summary" onClose={closePanel}>
          <ShareSummaryContent group={group} />
        </SidePanel>
      )}

      {deleting && (
        <Dialog
          title="Delete this payment?"
          confirmLabel="Delete"
          danger
          busy={deleteBusy}
          onCancel={() => setDeleting(null)}
          onConfirm={() => void remove()}
        >
          <p>
            {deleting.date} · {name(deleting.from_member)} → {name(deleting.to_member)} {formatMoney(deleting.amount_cents)} {currency}. The balances go back to
            what they were before it.
          </p>
          {deleteError && <ErrorText className="mt-2">{deleteError}</ErrorText>}
        </Dialog>
      )}
      {toast && <Toast message={toast.message} onUndo={undo} onDone={closeToast} />}
    </section>
  );
}
