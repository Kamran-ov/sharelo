import { useQuery, useQueryClient } from "@tanstack/react-query";
import { PausedReason } from "../../components/PausedRules";
import { serverMessage } from "../../lib/bankImport";
import { sharingIds } from "../../lib/sharing";
import { groupKey } from "../../pages/GroupShell";
import { useMemo, useState } from "react";
import { useLocation, useOutletContext } from "react-router-dom";

import { api, ApiError, type CategoryNode, type GroupDetail, type RecurringStatus, type RuleOut } from "../../api";
import { useServerZone } from "../../auth";
import NextPayments from "../../components/NextPayments";
import { NeedsInternet, useNeedsInternet } from "../../components/Offline";
import { Button, ErrorText } from "../../components/ui";
import { dateInZone, localToday } from "../../lib/dates";
import { inlineAmountBlock } from "../../lib/inlineAmount";
import { centsToInput, formatMoney } from "../../lib/money";
import { describeRule } from "../../lib/recurrence";
import { splitText, toRuleLike, type RuleLike } from "../../lib/ruleBody";
import { BANK_WARNING, draftRule, type RuleDraft, type RuleSource } from "../../lib/subscriptions";
import { YearlyTotal } from "../../components/FoundPayments";
import { ruleFieldPatch } from "../../pages/useRuleForm";
import { useSubscriptions } from "../../pages/useSubscriptions";
import { labelMap } from "../../lib/categories";
import DataTable, { type Column } from "../ui/DataTable";
import Dialog from "../ui/Dialog";
import { CellRefusal } from "../ui/EditableCell";
import FoundPaymentsTables, { NotRecurring } from "./FoundPaymentsTables";
import RulePanel from "./RulePanel";
import { useCategories } from "../../lib/categories";

type PanelState = { kind: "add" } | { kind: "draft"; draft: RuleLike; source: RuleSource; byBank: boolean } | { kind: "edit"; rule: RuleLike } | null;
type Confirm = { rule: RuleLike; kind: "skip" | "delete" } | null;
type Status = "Active" | "Paused" | "Ended";

// 076: this refusal is a sentence for the person, so its code stays out.
const errorText = (e: unknown) =>
  !(e instanceof ApiError) ? "Something went wrong" : e.code === "rule_needs_ended_member" ? serverMessage(e.code, e.detail) : e.detail || e.code;
const ACTION = "min-h-8 rounded-sm border border-line bg-card px-2 text-xs font-medium hover:bg-sunken disabled:opacity-50";

/** Ended = no occurrence left before its end date; the server stops generating then (014). */
export function ruleStatus(rule: RuleLike, today: string): Status {
  if (rule.end_date !== null && (rule.end_date < today || rule.next_date > rule.end_date)) return "Ended";
  return rule.paused ? "Paused" : "Active";
}

/**
 * Recurring rules on desktop (053 §5): one table with the schedule, next date, payer and split,
 * row actions, inline description and amount; the rule form opens in a side panel.
 */
export default function DesktopRecurring() {
  const group = useOutletContext<GroupDetail>();
  const qc = useQueryClient();
  const zone = useServerZone();
  const { hash } = useLocation();
  const base = `/groups/${group.id}/recurring`;
  const [panel, setPanel] = useState<PanelState>(null);
  const [panelError, setPanelError] = useState<string | null>(null);
  const [confirm, setConfirm] = useState<Confirm>(null);
  const [rowError, setRowError] = useState<{ id: number; text: string } | null>(null);
  const [working, setBusy] = useState(false);
  const blocked = useNeedsInternet();
  const busy = working || blocked !== null;

  const rulesQuery = useQuery({ queryKey: ["rules", group.id], queryFn: () => api<RuleOut[]>("GET", `${base}/`) });
  const treeQuery = useCategories(group.id);
  const subs = useSubscriptions(group.id);
  const status = useQuery({ queryKey: ["recurring-status", group.id], queryFn: () => api<RecurringStatus>("GET", `${base}/status/`) });
  const rules = useMemo(() => (rulesQuery.data ?? []).map(toRuleLike), [rulesQuery.data]);
  const tree = treeQuery.data;
  const categoryLabel = useMemo(() => labelMap(tree ?? []), [tree]);
  const today = localToday();

  const memberName = (id: number) => group.members.find((m) => m.id === id)?.display_name ?? "?";
  // A rule changes the yearly total and what is still suggested (066).
  const refresh = () => Promise.all([qc.invalidateQueries({ queryKey: ["rules", group.id] }), qc.invalidateQueries({ queryKey: groupKey(String(group.id)) }), subs.refresh()]);
  const hasFound = (subs.found.data?.tracked.length ?? 0) + (subs.found.data?.suggestions.length ?? 0) > 0;
  const openDraft = (draft: RuleDraft, source: RuleSource, byBank: boolean) => {
    setPanelError(null);
    setPanel({ kind: "draft", draft: draftRule(draft), source, byBank });
  };

  const save = async (body: Record<string, unknown>) => {
    setBusy(true);
    setPanelError(null);
    try {
      if (panel?.kind === "edit") await api("PATCH", `${base}/${panel.rule.id}/`, body);
      else await api("POST", `${base}/`, panel?.kind === "draft" ? { ...body, ...panel.source } : body);
      await refresh();
      setRowError(null);
      setPanel(null);
    } catch (e) {
      setPanelError(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  const act = async (rule: RuleLike, run: () => Promise<unknown>) => {
    setBusy(true);
    setRowError(null);
    setConfirm(null);
    try {
      await run();
      await refresh();
    } catch (e) {
      setRowError({ id: rule.id, text: errorText(e) });
    } finally {
      setBusy(false);
    }
  };

  const patchField = async (rule: RuleLike, body: Record<string, unknown>) => {
    if (Object.keys(body).length === 0) return; // load-state: an empty PATCH body, not a query result
    await api("PATCH", `${base}/${rule.id}/`, body);
    await refresh();
  };

  const open = (rule: RuleLike) => {
    setPanelError(null);
    setPanel({ kind: "edit", rule });
  };

  const columns: Column<RuleLike>[] = [
    {
      id: "description",
      header: "Description",
      cell: (r) => <span className="break-words font-medium">{r.description}</span>,
      sortValue: (r) => r.description.toLocaleLowerCase(),
      edit: {
        kind: "text",
        value: (r) => r.description,
        label: (r) => `Description of ${r.description}`,
        save: (r, value) => patchField(r, ruleFieldPatch(group, tree ?? [], r, { description: String(value) })),
      },
    },
    { id: "category", header: "Category", cell: (r) => <span className="break-words">{categoryLabel.get(r.category) ?? "—"}</span>, sortValue: (r) => categoryLabel.get(r.category) ?? "" },
    {
      id: "amount",
      header: `Amount (${group.currency})`,
      align: "end",
      width: "9rem",
      cell: (r) => <span data-testid="rule-amount">{formatMoney(r.amount_cents)}</span>,
      sortValue: (r) => r.amount_cents,
      edit: {
        kind: "amount",
        value: (r) => r.amount_cents,
        label: (r) => `Amount of ${r.description}`,
        save: (r, value) => {
          // A rule has one payer and no foreign amount (053 §1): only an exact split refuses.
          const reason = inlineAmountBlock({ split_type: r.split_type, payerCount: 1, foreign: false });
          if (reason) return Promise.reject(new CellRefusal(reason));
          return patchField(r, ruleFieldPatch(group, tree ?? [], r, { amountText: centsToInput(Number(value)) }));
        },
      },
    },
    { id: "cadence", header: "Cadence", cell: (r) => <span data-testid="cadence">{describeRule(r)}</span> },
    {
      id: "next",
      header: "Next date",
      width: "8rem",
      cell: (r) => <span data-testid="next-date">{ruleStatus(r, today) === "Ended" ? "—" : r.next_date}</span>,
      sortValue: (r) => r.next_date,
    },
    ...(group.is_solo
      ? []
      : [
          { id: "payer", header: "Paid by", cell: (r: RuleLike) => <span className="break-words">{memberName(r.payer)}</span>, sortValue: (r: RuleLike) => memberName(r.payer) },
          { id: "split", header: "Split", cell: (r: RuleLike) => splitText(r, sharingIds(group).length, sharingIds(group)) },
        ]),
    {
      id: "status",
      header: "Status",
      width: "6rem",
      cell: (r) => {
        const s = ruleStatus(r, today);
        return (
          <span data-testid="rule-status" className={s === "Active" ? "" : "rounded-pill bg-sunken px-2 py-0.5 text-xs font-medium text-muted"}>
            {s}
          </span>
        );
      },
      sortValue: (r) => ruleStatus(r, today),
    },
    {
      id: "actions",
      header: "Actions",
      cell: (r) => (
        <div className="flex flex-col gap-1 py-1" onClick={(e) => e.stopPropagation()}>
          <div className="flex flex-wrap gap-1">
            <button
              type="button"
              className={ACTION}
              disabled={busy}
              aria-label={`${r.paused ? "Resume" : "Pause"} ${r.description}`}
              onClick={() => act(r, () => api("POST", `${base}/${r.id}/${r.paused ? "resume" : "pause"}`))}
            >
              {r.paused ? "Resume" : "Pause"}
            </button>
            {r.paused_for != null && (
              <button type="button" className={ACTION} disabled={busy} aria-label={`Keep ${r.description} paused`} onClick={() => act(r, () => api("POST", `${base}/${r.id}/pause`))}>
                Keep paused
              </button>
            )}
            <button type="button" className={ACTION} aria-label={`Skip next ${r.description}`} onClick={() => { setRowError(null); setConfirm({ rule: r, kind: "skip" }); }}>
              Skip next
            </button>
            <button type="button" className={`${ACTION} border-danger text-danger`} aria-label={`Delete ${r.description}`} onClick={() => { setRowError(null); setConfirm({ rule: r, kind: "delete" }); }}>
              Delete
            </button>
          </div>
          <PausedReason group={group} rule={r} />
          {rowError?.id === r.id && <ErrorText className="text-xs">{rowError.text}</ErrorText>}
        </div>
      ),
    },
  ];

  const lastRun = status.data ? (status.data.last_run_at ? dateInZone(status.data.last_run_at, zone) : "never") : "…";

  return (
    <section data-desktop-screen="recurring" className="flex flex-col gap-4">
      <NeedsInternet what="Changing recurring expenses" />
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="font-heading text-xl font-semibold">Recurring expenses</h1>
          <p className="text-sm text-muted" data-testid="job-status">
            Recurring expenses are created by the daily job; last run: {status.isError ? "unknown" : lastRun}
          </p>
          <YearlyTotal subs={subs} />
        </div>
        <Button
          variant="primary"
          className="min-h-10"
          disabled={!tree}
          onClick={() => {
            setPanelError(null);
            setPanel({ kind: "add" });
          }}
        >
          Add rule
        </Button>
      </div>

      {(rules.length > 0 || (subs.found.data?.tracked.length ?? 0) > 0) && <NextPayments groupId={group.id} className="max-w-[640px]" />}
      <FoundPaymentsTables subs={subs} currency={group.currency} onRule={openDraft} highlight={hash} />
      {hasFound && <h2 className="font-heading text-md font-semibold">Recurring rules</h2>}

      <DataTable
        label="Recurring expenses"
        rows={rules}
        rowKey={(r) => r.id}
        columns={columns}
        loading={rulesQuery.isPending || treeQuery.isPending}
        error={rulesQuery.error ?? treeQuery.error}
        onRetry={() => {
          if (rulesQuery.isError) void rulesQuery.refetch();
          if (treeQuery.isError) void treeQuery.refetch();
        }}
        emptyText="No recurring expenses yet. Add rule creates one: rent, subscriptions, anything that repeats."
        onOpen={open}
        tree={tree}
        rowLabel={(r) => r.description}
      />

      <NotRecurring subs={subs} />

      {panel && tree && (
        <RulePanel
          key={panel.kind === "edit" ? panel.rule.id : panel.kind === "draft" ? `draft-${JSON.stringify(panel.source)}` : "add"}
          group={group}
          tree={tree}
          editing={panel.kind === "edit" ? panel.rule : undefined}
          draft={panel.kind === "draft" ? panel.draft : undefined}
          warning={panel.kind === "draft" && panel.byBank ? BANK_WARNING : undefined}
          error={panelError ?? blocked}
          busy={busy}
          onSubmit={save}
          onClose={() => setPanel(null)}
        />
      )}

      {confirm && (
        <Dialog
          title={confirm.kind === "skip" ? "Skip the next date?" : "Delete this recurring expense?"}
          confirmLabel={confirm.kind === "skip" ? "Skip it" : "Delete it"}
          danger={confirm.kind === "delete"}
          busy={busy}
          onCancel={() => setConfirm(null)}
          onConfirm={() => {
            const { rule, kind } = confirm;
            void act(rule, () => (kind === "skip" ? api("POST", `${base}/${rule.id}/skip`) : api("DELETE", `${base}/${rule.id}/`)));
          }}
        >
          {confirm.kind === "skip"
            ? `Skip ${confirm.rule.next_date} for ${confirm.rule.description}? No expense is created for that date.`
            : `Delete ${confirm.rule.description}? Expenses it already created stay.`}
        </Dialog>
      )}
    </section>
  );
}
