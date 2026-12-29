import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import { useLocation, useOutletContext } from "react-router-dom";

import { api, ApiError, type CategoryNode, type GroupDetail, type RuleOut } from "../api";
import { FoundFailure, NotRecurring, Suggestions, Tracked, YearlyTotal } from "../components/FoundPayments";
import NextPayments from "../components/NextPayments";
import { NeedsInternet, useNeedsInternet } from "../components/Offline";
import { Button, ErrorText, Fab, IconTile, LoadFailure, SectionTitle } from "../components/ui";
import { formatMoney } from "../lib/money";
import { describeRule } from "../lib/recurrence";
import { splitText, toRuleLike, type RuleLike } from "../lib/ruleBody";
import { BANK_WARNING, draftRule, type RuleDraft, type RuleSource } from "../lib/subscriptions";
import { PausedReason } from "../components/PausedRules";
import { serverMessage } from "../lib/bankImport";
import { sharingIds } from "../lib/sharing";
import { groupKey } from "./GroupShell";
import RuleSheet from "./RuleSheet";
import { useSubscriptions } from "./useSubscriptions";
import { useCategories } from "../lib/categories";

type SheetState = { kind: "add" } | { kind: "draft"; draft: RuleLike; source: RuleSource; byBank: boolean } | { kind: "edit"; rule: RuleLike } | null;
type Confirm = { id: number; kind: "skip" | "delete" } | null;

// 076: this refusal is a sentence for the person, so its code stays out.
const errorText = (e: unknown) =>
  !(e instanceof ApiError) ? "Something went wrong" : e.code === "rule_needs_ended_member" ? serverMessage(e.code, e.detail) : e.detail || e.code;
const small = "min-h-11 rounded-md border border-line bg-card px-3 text-sm font-medium";

export default function Recurring() {
  const group = useOutletContext<GroupDetail>();
  const qc = useQueryClient();
  const { hash } = useLocation();
  const [sheet, setSheet] = useState<SheetState>(null);
  const [confirm, setConfirm] = useState<Confirm>(null);
  const [sheetError, setSheetError] = useState<string | null>(null);
  const [rowError, setRowError] = useState<{ id: number; text: string } | null>(null);
  const [working, setBusy] = useState(false);
  const blocked = useNeedsInternet();
  const busy = working || blocked !== null;
  const base = `/groups/${group.id}/recurring`;

  const rulesQuery = useQuery({ queryKey: ["rules", group.id], queryFn: () => api<RuleOut[]>("GET", `${base}/`) });
  const tree = useCategories(group.id);
  const subs = useSubscriptions(group.id);
  const rules = useMemo(() => (rulesQuery.data ?? []).map(toRuleLike), [rulesQuery.data]);

  useEffect(() => {
    if (rules.length > 0 && hash.startsWith("#rule-")) document.getElementById(hash.slice(1))?.scrollIntoView?.({ block: "center" });
  }, [hash, rules.length]);

  const memberName = (id: number) => group.members.find((m) => m.id === id)?.display_name ?? "?";
  // A rule changes the yearly total and what is still suggested (066).
  const refresh = () => Promise.all([qc.invalidateQueries({ queryKey: ["rules", group.id] }), qc.invalidateQueries({ queryKey: groupKey(String(group.id)) }), subs.refresh()]);
  const tracked = subs.found.data?.tracked.length ?? 0;
  const hasFound = tracked + (subs.found.data?.suggestions.length ?? 0) > 0;

  useEffect(() => {
    if (tracked > 0 && hash.startsWith("#sub-")) document.getElementById(hash.slice(1))?.scrollIntoView?.({ block: "center" });
  }, [hash, tracked]);

  const openDraft = (draft: RuleDraft, source: RuleSource, byBank: boolean) => {
    setSheetError(null);
    setSheet({ kind: "draft", draft: draftRule(draft), source, byBank });
  };

  const save = async (body: Record<string, unknown>) => {
    setBusy(true);
    setSheetError(null);
    try {
      if (sheet?.kind === "edit") await api("PATCH", `${base}/${sheet.rule.id}/`, body);
      else await api("POST", `${base}/`, sheet?.kind === "draft" ? { ...body, ...sheet.source } : body);
      await refresh();
      setRowError(null);
      setSheet(null);
    } catch (e) {
      setSheetError(errorText(e));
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

  return (
    <section className="px-5 pb-4">
      <NeedsInternet what="Changing recurring expenses" className="mb-3" />
      <YearlyTotal subs={subs} />
      <FoundFailure subs={subs} className="mt-2" />
      {(rules.length > 0 || tracked > 0) && <NextPayments groupId={group.id} className="mt-3" />}
      <Suggestions subs={subs} currency={group.currency} onRule={openDraft} />
      <Tracked subs={subs} currency={group.currency} onRule={openDraft} highlight={hash} />
      {hasFound && <SectionTitle>Recurring rules</SectionTitle>}
      {rulesQuery.isPending && <p className="pt-2 text-muted">Loading…</p>}
      {rulesQuery.isError && <LoadFailure className="mt-2" label="recurring expenses" error={rulesQuery.error} retrying={rulesQuery.isFetching} onRetry={() => void rulesQuery.refetch()} />}
      {rulesQuery.isSuccess && rules.length === 0 && <p className="pt-2 text-muted">No recurring expenses yet.</p>}
      <ul className="overflow-hidden rounded-card border border-line bg-card empty:hidden [&>li+li]:border-t [&>li+li]:border-line-subtle">
        {rules.map((rule) => (
          <li
            key={rule.id}
            id={`rule-${rule.id}`}
            data-testid="rule-row"
            data-highlight={hash === `#rule-${rule.id}` ? "true" : "false"}
            className={`space-y-2 px-4 py-3.5 ${hash === `#rule-${rule.id}` ? "bg-highlight-soft" : ""}`}
          >
            <div className="flex items-center gap-3">
              <IconTile name="repeat" />
              <span className="min-w-0 flex-1 break-words font-semibold">
                {rule.description}
                {rule.paused && <span className="ml-2 rounded-pill bg-sunken px-2 py-0.5 text-xs font-medium text-muted">Paused</span>}
              </span>
              <span className="shrink-0 font-heading font-semibold" data-testid="rule-amount">
                {formatMoney(rule.amount_cents)}
              </span>
            </div>
            <div className="text-sm text-muted">
              <span className="break-words">{describeRule(rule)}</span> · next <span data-testid="next-date">{rule.next_date}</span>
            </div>
            {!group.is_solo && (
              <div className="break-words text-sm text-muted">
                {memberName(rule.payer)} paid · {splitText(rule, sharingIds(group).length, sharingIds(group))}
              </div>
            )}
            <PausedReason group={group} rule={rule} />
            <div className="flex flex-wrap gap-2">
              <button type="button" className={small} onClick={() => { setSheetError(null); setSheet({ kind: "edit", rule }); }}>
                Edit
              </button>
              <button
                type="button"
                className={small}
                disabled={busy}
                onClick={() => act(rule, () => api("POST", `${base}/${rule.id}/${rule.paused ? "resume" : "pause"}`))}
              >
                {rule.paused ? "Resume" : "Pause"}
              </button>
              {rule.paused_for != null && (
                <button type="button" className={small} disabled={busy} onClick={() => act(rule, () => api("POST", `${base}/${rule.id}/pause`))}>
                  Keep paused
                </button>
              )}
              <button type="button" className={small} onClick={() => { setRowError(null); setConfirm({ id: rule.id, kind: "skip" }); }}>
                Skip next
              </button>
              <button type="button" className={`${small} border-danger text-danger`} onClick={() => { setRowError(null); setConfirm({ id: rule.id, kind: "delete" }); }}>
                Delete
              </button>
            </div>
            {confirm?.id === rule.id && (
              <div role="alertdialog" aria-label={confirm.kind === "skip" ? "Confirm skip" : "Confirm delete"} className="space-y-2 rounded-card border border-line bg-ground p-3">
                <p className="break-words">
                  {confirm.kind === "skip"
                    ? `Skip ${rule.next_date}? No expense is created for that date.`
                    : "Delete this recurring expense? Expenses it already created stay."}
                </p>
                <div className="flex gap-2">
                  <Button className="flex-1" onClick={() => setConfirm(null)}>
                    Keep
                  </Button>
                  <button
                    type="button"
                    className="min-h-11 flex-1 rounded-md bg-primary font-medium text-on-primary"
                    disabled={busy}
                    onClick={() => act(rule, () => (confirm.kind === "skip" ? api("POST", `${base}/${rule.id}/skip`) : api("DELETE", `${base}/${rule.id}/`)))}
                  >
                    {confirm.kind === "skip" ? "Skip it" : "Delete it"}
                  </button>
                </div>
              </div>
            )}
            {rowError?.id === rule.id && (
              <ErrorText>{rowError.text}</ErrorText>
            )}
          </li>
        ))}
      </ul>
      <NotRecurring subs={subs} />
      <div className="pointer-events-none sticky bottom-24 flex justify-end pt-4">
        <Fab label="Add recurring expense" disabled={!tree.data} onClick={() => { setSheetError(null); setSheet({ kind: "add" }); }} />
      </div>
      {sheet && tree.data && (
        <RuleSheet
          key={sheet.kind === "edit" ? sheet.rule.id : sheet.kind}
          group={group}
          tree={tree.data}
          editing={sheet.kind === "edit" ? sheet.rule : undefined}
          draft={sheet.kind === "draft" ? sheet.draft : undefined}
          warning={sheet.kind === "draft" && sheet.byBank ? BANK_WARNING : undefined}
          error={sheetError ?? blocked}
          busy={busy}
          onSubmit={save}
          onClose={() => setSheet(null)}
        />
      )}
    </section>
  );
}
