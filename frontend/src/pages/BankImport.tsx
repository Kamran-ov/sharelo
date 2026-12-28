import { useQueryClient } from "@tanstack/react-query";
import { sharingIds } from "../lib/sharing";
import { useMemo, useState } from "react";
import { Link, useOutletContext } from "react-router-dom";

import { api, ApiError, type GroupDetail, type ReviewRow } from "../api";
import DraftStatus from "../components/DraftStatus";
import PaymentParts from "../components/PaymentParts";
import RememberConflicts from "../components/RememberConflicts";
import Sheet from "../components/Sheet";
import { Button, Chip, LoadFailure, LoadingBlock } from "../components/ui";
import { hintsText, newValueText } from "../lib/bankFormats";
import BankUploadForm from "./BankUploadForm";
import RefundLinkSheet from "./RefundLinkSheet";
import {
  bulkConfirmText,
  bulkLabel,
  canRemember,
  chosenItem,
  draftProblem,
  includeTargets,
  isFlagged,
  withInclude,
  type Draft,
  decidedLine,
  decisionButtons,
  flagLine,
  historyHint,
  keepChosenRemember,
  lastUploadNotice,
  paymentAmount,
  refusalText,
  rememberChange,
  rememberConflicts,
  ruleText,
  skipHint,
  reimportLine,
  resolveBody,
  resultLine,
  REVIEW_CHIPS,
  reviewOrder,
  rowChoice,
  splitLabel,
  totalsText,
  type Decision,
  type OutcomeContext,
  type Params,
  type RememberConflict,
} from "../lib/bankImport";
import { ALREADY_DECIDED, bankRowsKey, errorText, shopsOf, useBankImport, type ChosenResult, type Shops } from "./useBankImport";
import { pickerTree } from "../lib/categories";
import { useRowDrafts } from "./useRowDrafts";

export { ALREADY_DECIDED, bankRowsKey };

interface Done {
  row: ReviewRow;
  line: string;
}

export default function BankImport() {
  const group = useOutletContext<GroupDetail>();
  const qc = useQueryClient();
  const me = group.my_member_id ?? 0;
  const memberIds = sharingIds(group);
  const solo = group.is_solo;
  const bank = useBankImport(group);
  const { state, tree, list, names, bulk, setBulk, refreshAfterWrite, runBulk } = bank;
  const [refund, setRefund] = useState<ReviewRow | null>(null);
  // 064: category, description, decision, Include and Remember per row, saved as they are made.
  const drafts = useRowDrafts(group.id, solo);
  const [conflicts, setConflicts] = useState<{ list: RememberConflict[]; chosen: Record<string, string> } | null>(null);
  const [errors, setErrors] = useState<Record<number, string>>({});
  const [done, setDone] = useState<Record<number, Done>>({});
  const [addAnyway, setAddAnyway] = useState<Record<number, boolean>>({});
  const [busy, setBusy] = useState<number | null>(null);
  const [menuOpen, setMenuOpen] = useState(false);
  const [importing, setImporting] = useState(false);
  const [importError, setImportError] = useState<string | null>(null);
  const [imported, setImported] = useState<{ result: ChosenResult; shops: Shops } | null>(null);

  const rows = useMemo(() => {
    const byId = new Map<number, ReviewRow>();
    for (const r of list.data?.rows ?? []) byId.set(r.id, r);
    // Rows decided in this visit stay where they were, with their Undo, until the chip changes.
    for (const d of Object.values(done)) byId.set(d.row.id, d.row);
    const ordered = [...byId.values()];
    if (state === "done" || state === "skipped") return ordered;
    return ordered.sort(reviewOrder);
  }, [list.data, done, state]);

  const pickState = (next: string) => {
    setDone({});
    bank.pickState(next);
  };

  const failed = async (row: ReviewRow, e: unknown) => {
    setErrors((x) => ({ ...x, [row.id]: errorText(e) }));
    if (e instanceof ApiError && e.code === "row_already_resolved") await qc.invalidateQueries({ queryKey: bankRowsKey(group.id) });
  };

  const decide = async (row: ReviewRow, decision: Decision) => {
    if (!row.suggestion) return;
    const draft = draftOf(row);
    const triple = tripleOf(row);
    if (!triple) return;
    const label = splitLabel(triple.preset, triple.params, me, memberIds);
    const description = draft.description.trim();
    if (decision !== "skip" && !description) {
      setErrors((x) => ({ ...x, [row.id]: "Add a description" }));
      return;
    }
    setBusy(row.id);
    setErrors((e) => ({ ...e, [row.id]: "" }));
    try {
      await api("POST", `/groups/${group.id}/bank-rows/${row.id}/resolve`, resolveBody(decision, triple, draft.remember, decision === "skip" ? undefined : description));
      setDone((d) => ({ ...d, [row.id]: { row, line: resultLine(decision, names.get(triple.category) ?? "", label, decision === "skip" ? undefined : description, solo) } }));
      drafts.forget([row.id]);
      await refreshAfterWrite();
    } catch (e) {
      await failed(row, e);
    } finally {
      setBusy(null);
    }
  };

  const link = async (row: ReviewRow) => {
    const recorded = row.possibly_recorded;
    if (!recorded) return;
    setBusy(row.id);
    setErrors((e) => ({ ...e, [row.id]: "" }));
    try {
      await api("POST", `/groups/${group.id}/bank-rows/${row.id}/link`, { expense: recorded.expense });
      setDone((d) => ({ ...d, [row.id]: { row, line: `Linked to ${recorded.description}` } }));
      drafts.forget([row.id]);
      await refreshAfterWrite();
    } catch (e) {
      await failed(row, e);
    } finally {
      setBusy(null);
    }
  };

  const undo = async (row: ReviewRow) => {
    setBusy(row.id);
    try {
      await api("POST", `/groups/${group.id}/bank-rows/${row.id}/undo`);
      setDone((d) => {
        const next = { ...d };
        delete next[row.id];
        return next;
      });
      await refreshAfterWrite();
    } catch (e) {
      setErrors((x) => ({ ...x, [row.id]: errorText(e) }));
    } finally {
      setBusy(null);
    }
  };

  const openBulk = (ids: number[]) => bank.openBulk(ids, rows);

  // ---- 062: the include model (same rule as desktop, `lib/bankImport.ts`) ----
  const splits = list.data?.category_splits ?? {};
  /** A card that can be imported: pending, not decided in this visit, not money in. */
  const includable = (r: ReviewRow) => !!r.suggestion && !done[r.id] && r.direction !== "in";
  const decidedView = state === "done" || state === "skipped";
  const shownPending = decidedView ? [] : rows.filter(includable);
  /** The draft a card stands for: exactly what the card shows (category, text, remember, split). */
  const draftOf = (r: ReviewRow): Draft => drafts.draftOf(r);
  const tripleOf = (r: ReviewRow) => rowChoice(r.suggestion!, splits, draftOf(r).category, solo);
  const setInclude = (targets: ReviewRow[], include: boolean) => drafts.update(targets, (d) => ({ include: withInclude(d, include).include }));
  const outcome: OutcomeContext = { me, memberIds, categoryName: (id) => names.get(id) ?? "" };
  const included = shownPending.filter((r) => draftOf(r).include);
  const problems = included.filter((r) => draftProblem(draftOf(r), tripleOf(r)) !== null);
  const inConflict = new Set(rememberConflicts(included, draftOf, tripleOf, outcome).flatMap((c) => c.options.flatMap((o) => o.rows)));

  /** Rows that would remember different things for one shop are settled first (064). */
  const startImport = () => {
    const list = rememberConflicts(included, draftOf, tripleOf, outcome);
    if (list.length > 0) setConflicts({ list, chosen: {} });
    else void runImport();
  };

  const runImport = async (settled?: { list: RememberConflict[]; chosen: Record<string, string> }) => {
    setConflicts(null);
    const shown = included.map((r) => chosenItem(r.id, draftOf(r), tripleOf(r) ?? { category: draftOf(r).category, preset: "personal", params: {} }, isFlagged(r)));
    const items = settled ? keepChosenRemember(shown, settled.list, settled.chosen) : shown;
    const shops = shopsOf(included);
    setImporting(true);
    setImportError(null);
    try {
      const res = await drafts.duringImport(async () => {
        const done = await bank.resolveChosen(items);
        drafts.forget([...done.created.map((c) => c.row), ...done.skipped]);
        return done;
      });
      setErrors((old) => {
        const next = { ...old };
        for (const r of res.refused) next[r.row] = `Not added: ${refusalText(r.code)}`;
        return next;
      });
      // A refused row stays, excluded, for a look of its own.
      const refused = new Set(res.refused.map((r) => r.row));
      setInclude(included.filter((r) => refused.has(r.id)), false);
      setImported({ result: res, shops });
    } catch (e) {
      setImportError(errorText(e));
    } finally {
      setImporting(false);
    }
  };

  const reshape = async (row: ReviewRow, how: "split" | "merge") => {
    setBusy(row.id);
    setErrors((e) => ({ ...e, [row.id]: "" }));
    try {
      await (how === "split" ? bank.splitPayment(row.id) : bank.mergePayment(row.id));
    } catch (e) {
      await failed(row, e);
    } finally {
      setBusy(null);
    }
  };

  const paymentBlock = (row: ReviewRow, pending: boolean) =>
    row.payment ? (
      <PaymentParts payment={row.payment} pending={pending} busy={busy !== null} onSplit={() => reshape(row, "split")} onMerge={() => reshape(row, "merge")} />
    ) : null;
  const notice = lastUploadNotice(list.data?.last_upload);

  const summary = list.data?.bulk;
  // Exactly the rows the server counted in `bulk`: the confirm restates what is sent.
  const bulkIds = (list.data?.rows ?? []).filter((r) => r.bulk_eligible && !done[r.id]).map((r) => r.id);
  const showBulk = (state === "to_review" || state === "suggested") && summary && summary.count > 0 && bulkIds.length === summary.count;

  return (
    <section className="space-y-4 px-5 pb-4">
      <div className="flex items-center justify-between gap-2">
        <h2 className="font-heading text-lg font-semibold">Import bank file</h2>
        <span className="flex items-center gap-1">
        {shownPending.length > 0 && (
          <span className="relative">
            <button
              type="button"
              aria-haspopup="menu"
              aria-expanded={menuOpen}
              data-testid="review-menu"
              className="min-h-11 px-2 text-sm text-primary"
              onClick={() => setMenuOpen((o) => !o)}
            >
              Menu
            </button>
            {menuOpen && (
              <span role="menu" className="absolute right-0 top-full z-30 mt-1 flex w-56 flex-col overflow-hidden rounded-card border border-line bg-card py-1 shadow-segment">
                {[
                  { include: true, label: "Include all shown" },
                  { include: false, label: "Exclude all shown" },
                ].map((m) => (
                  <button
                    key={m.label}
                    type="button"
                    role="menuitem"
                    className="min-h-11 px-4 text-left text-sm hover:bg-highlight-soft"
                    onClick={() => {
                      setInclude(includeTargets(shownPending, m.include), m.include);
                      setMenuOpen(false);
                    }}
                  >
                    {m.label}
                  </button>
                ))}
              </span>
            )}
          </span>
        )}
        <Link to={`/g/${group.id}/expenses`} className="min-h-11 content-center text-sm text-primary">
          Back to expenses
        </Link>
        </span>
      </div>
      <BankUploadForm group={group} bank={bank} />
      <div role="group" aria-label="Filter bank rows" className="flex flex-wrap gap-2">
        {REVIEW_CHIPS.map((c) => (
          <Chip key={c.state} data-testid={`chip-${c.state}`} selected={state === c.state} onClick={() => pickState(c.state)}>
            {c.label}
            {list.data && <span className="text-muted">{list.data.counts[c.state]}</span>}
          </Chip>
        ))}
      </div>
      {showBulk && (
        <Button variant="primary" data-testid="bulk-accept" className="w-full" disabled={busy !== null} onClick={() => drafts.beforeBulk(() => openBulk(bulkIds))}>
          {bulkLabel(summary.count, summary.totals, group.currency)}
        </Button>
      )}
      {!decidedView && (included.length > 0 || drafts.save.state !== "idle") && (
        <div role="region" aria-label="Import ticked rows" className="sticky top-0 z-10 -mx-5 space-y-1 border-b border-line-subtle bg-ground px-5 py-2">
          {/* 064: in the sticky bar, so a failed save is seen from any card. */}
          <DraftStatus save={drafts.save} onRetry={() => void drafts.flush()} />
          {included.length > 0 && (
            <>
          <Button variant="primary" data-testid="import-chosen" className="w-full" disabled={importing || busy !== null || problems.length > 0} onClick={startImport}>
            {importing ? "Importing…" : `Import ${included.length} as shown`}
          </Button>
          <p className="text-xs text-muted">
            Adds each ticked row with the category, description and split on its card. Unticked rows stay here for later.
            {problems.length > 0 && <span className="text-danger"> {problems.length} ticked rows need a fix first.</span>}
          </p>
            </>
          )}
          {importError && (
            <p role="alert" className="break-words text-sm text-danger">
              {importError}
            </p>
          )}
        </div>
      )}
      {(list.isPending || tree.isPending) && !list.isError && !tree.isError && <LoadingBlock label="the review list" />}
      {(list.isError || tree.isError) && (
        <LoadFailure
          label="the review list"
          error={list.error ?? tree.error}
          retrying={list.isFetching || tree.isFetching}
          onRetry={() => [list, tree].filter((q) => q.isError).forEach((q) => void q.refetch())}
        />
      )}
      {notice && (
        <p data-testid="last-upload" role="status" className="break-words rounded-md bg-highlight-soft p-3 text-sm">
          {notice}
        </p>
      )}
      {list.isSuccess && rows.length === 0 && <p className="text-muted">{state === "to_review" ? "Nothing to review." : "Nothing here."}</p>}
      <ul className="space-y-3">
        {rows.map((row) => {
          const finished = done[row.id];
          const shop = row.merchant || row.description;
          const shown = paymentAmount(row, group.currency);
          const amount = (
            <span data-testid="row-amount" className="shrink-0 content-center pt-2 text-right">
              {shown.main}
              {shown.converted && <span className="block text-xs text-muted">= {shown.converted}</span>}
            </span>
          );
          if (finished || !row.suggestion) {
            const line = finished ? finished.line : decidedLine(row.status ?? "pending", row.result, row.skip_reason);
            return (
              <li key={row.id} data-testid="bank-row" className="rounded-card border border-line bg-card p-3">
                <div className="flex items-start justify-between gap-2">
                  <span className="min-w-0 break-words font-medium">{shop}</span>
                  {amount}
                </div>
                <div className="text-sm text-muted">{row.date}</div>
                {paymentBlock(row, false)}
                <div className="mt-2 flex items-center justify-between gap-2">
                  <span data-testid="result-line" className="min-w-0 break-words text-sm">
                    {line}
                  </span>
                  <button type="button" className="min-h-11 shrink-0 px-3 text-primary" disabled={busy === row.id} onClick={() => undo(row)}>
                    Undo
                  </button>
                </div>
                {errors[row.id] && (
                  <p role="alert" className="break-words text-sm text-danger">
                    {errors[row.id]}
                  </p>
                )}
              </li>
            );
          }
          if (row.direction === "in") {
            // 060: money in never becomes an expense — skip it, or note it against a purchase.
            return (
              <li key={row.id} data-testid="bank-row" data-direction="in" className="rounded-card border border-line bg-card p-3">
                <div className="flex items-start justify-between gap-2">
                  <span className="min-w-0 break-words font-medium">{shop}</span>
                  {amount}
                </div>
                <div className="text-sm text-muted">
                  {row.date} ·{" "}
                  <span data-testid="money-in-badge" className="rounded-pill bg-highlight-soft px-2 text-xs font-medium text-ink">
                    Money in
                  </span>
                </div>
                {row.hints.length > 0 && (
                  <div data-testid="row-hints" className="break-words text-xs text-muted">
                    {hintsText(row.hints)}
                  </div>
                )}
                {paymentBlock(row, true)}
                <div className="mt-2 grid grid-cols-2 gap-2">
                  <Button disabled={busy !== null} data-testid="refund-link" onClick={() => setRefund(row)}>
                    Link to an expense
                  </Button>
                  <Button disabled={busy !== null} onClick={() => decide(row, "skip")}>
                    Skip
                  </Button>
                </div>
                {errors[row.id] && (
                  <p role="alert" className="break-words text-sm text-danger">
                    {errors[row.id]}
                  </p>
                )}
              </li>
            );
          }
          const s = row.suggestion;
          const draft = draftOf(row);
          const triple = tripleOf(row);
          const change = rememberChange(row, draft, triple, outcome);
          const label = triple ? splitLabel(triple.preset, triple.params as Params, me, memberIds) : "";
          const text = draft.description;
          const hint = skipHint(s) ?? historyHint(s);
          const flagged = row.possibly_recorded && !addAnyway[row.id] ? row.possibly_recorded : null;
          // The "added by hand" card wins: it offers Link. Both keep the row out of bulk.
          const reimported = !flagged && row.possibly_reimported && !addAnyway[row.id] ? row.possibly_reimported : null;
          const quiet = flagged !== null || reimported !== null;
          return (
            <li key={row.id} data-testid="bank-row" className="rounded-card border border-line bg-card p-3">
              <div className="flex items-start justify-between gap-2">
                {quiet ? (
                  <span className="min-w-0 break-words font-medium">{shop}</span>
                ) : (
                  <input
                    aria-label={`Description for ${shop}`}
                    className="min-h-11 w-full min-w-0 rounded-md border border-line bg-card px-3 font-medium"
                    maxLength={300}
                    value={text}
                    onChange={(e) => drafts.update([row], () => ({ description: e.target.value }))}
                  />
                )}
                {amount}
              </div>
              {!quiet && (
                <div data-testid="bank-text" className="break-words text-xs text-muted">
                  {shop}
                </div>
              )}
              <div className="text-sm text-muted">
                {row.date}
                {!quiet && hint && (
                  <span data-testid="history-hint" className="ml-2">
                    · {hint}
                  </span>
                )}
              </div>
              {row.hints.length > 0 && (
                <div data-testid="row-hints" className="break-words text-xs text-muted">
                  {hintsText(row.hints)}
                </div>
              )}
              {newValueText(row.new_values) && (
                <span data-testid="new-value" className="mt-1 inline-block break-words rounded-pill bg-highlight-soft px-2 text-xs font-medium">
                  {newValueText(row.new_values)}
                </span>
              )}
              {paymentBlock(row, true)}
              <label className="flex min-h-11 items-center gap-3 text-sm">
                <input
                  type="checkbox"
                  className="size-5"
                  aria-label={`Include ${shop}`}
                  checked={draft.include}
                  onChange={(e) => setInclude([row], e.target.checked)}
                />
                <span data-testid="import-as" className="min-w-0 break-words">
                  {!draft.include
                    ? "Include in Import"
                    : draft.decision === "skip"
                      ? "Import skips it"
                      : `Import adds it as ${draft.decision === "personal" ? "Personal" : `Shared · ${label || "no shared split"}`}`}
                </span>
              </label>
              {flagged ? (
                <div data-testid="possibly-recorded" className="mt-2 space-y-2 rounded-md bg-highlight-soft p-3">
                  <p className="break-words text-sm">{flagLine(flagged)}</p>
                  <div className="grid grid-cols-3 gap-2">
                    <Button variant="primary" disabled={busy !== null} onClick={() => link(row)}>
                      Link
                    </Button>
                    <Button disabled={busy !== null} onClick={() => setAddAnyway((a) => ({ ...a, [row.id]: true }))}>
                      Add anyway
                    </Button>
                    <Button disabled={busy !== null} onClick={() => decide(row, "skip")}>
                      Skip
                    </Button>
                  </div>
                </div>
              ) : reimported ? (
                <div data-testid="possibly-reimported" className="mt-2 space-y-2 rounded-md bg-highlight-soft p-3">
                  <p className="break-words text-sm">{reimportLine(reimported)}</p>
                  <div className="grid grid-cols-2 gap-2">
                    <Button variant="primary" disabled={busy !== null} onClick={() => decide(row, "skip")}>
                      Skip
                    </Button>
                    <Button disabled={busy !== null} onClick={() => setAddAnyway((a) => ({ ...a, [row.id]: true }))}>
                      Add anyway
                    </Button>
                  </div>
                </div>
              ) : (
                <div className="mt-2 space-y-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <select
                      aria-label={`Category for ${shop}`}
                      className="min-h-11 max-w-full rounded-pill border border-line px-3 text-sm"
                      value={triple?.category ?? s.category}
                      onChange={(e) => drafts.update([row], () => ({ category: Number(e.target.value) }))}
                    >
                      {pickerTree(tree.data ?? [], triple?.category ?? s.category).map((p) => (
                        <optgroup key={p.id} label={p.name}>
                          {p.children.map((k) => (
                            <option key={k.id} value={k.id}>
                              {k.name}
                            </option>
                          ))}
                        </optgroup>
                      ))}
                    </select>
                    {!solo && (
                      <span data-testid="split-label" className="text-sm text-muted">
                        {label}
                      </span>
                    )}
                  </div>
                  <div className={`grid gap-2 ${solo ? "grid-cols-2" : "grid-cols-3"}`}>
                    {decisionButtons(solo).map(({ decision: d, label: text }) => (
                      <button
                        key={d}
                        type="button"
                        disabled={busy !== null || !triple}
                        className={`min-h-12 rounded-md border text-md capitalize ${d === draft.decision ? "border-highlight bg-highlight-soft font-semibold" : "border-line bg-card"}`}
                        onClick={() => decide(row, d)}
                      >
                        {text}
                      </button>
                    ))}
                  </div>
                  <label className="flex min-h-11 items-center gap-3 text-sm">
                    <input
                      type="checkbox"
                      className="size-5"
                      aria-label="Remember for this shop"
                      checked={draft.remember}
                      disabled={!canRemember(row)}
                      onChange={(e) => drafts.update([row], () => ({ remember: e.target.checked }))}
                    />
                    <span className="min-w-0 break-words">Remember for this shop{draft.remember && ` (Skip = always skip ‘${row.shop_key}’)`}</span>
                  </label>
                  {draft.remember && row.saved_rule && (
                    <p data-testid="remember-change" className="break-words text-xs text-muted">
                      {/* The buttons decide at once, so the saved rule is named even when Import would not change it. */}
                      {change ?? `Saved rule: ${ruleText(row.saved_rule, outcome)}. A different choice will change it.`}
                    </p>
                  )}
                  {inConflict.has(row.id) && (
                    <p data-testid="remember-conflict" className="break-words text-xs text-danger">
                      Other rows of this shop remember something else.
                    </p>
                  )}
                </div>
              )}
              {errors[row.id] && (
                <p role="alert" className="break-words text-sm text-danger">
                  {errors[row.id]}
                </p>
              )}
            </li>
          );
        })}
      </ul>
      {refund && (
        <RefundLinkSheet
          group={group}
          row={refund}
          onClose={() => setRefund(null)}
          onLinked={async (line) => {
            setDone((d) => ({ ...d, [refund.id]: { row: refund, line } }));
            setRefund(null);
            await refreshAfterWrite();
          }}
        />
      )}
      {conflicts && (
        <Sheet title="Which one should be remembered?" onClose={() => setConflicts(null)}>
          <div className="space-y-4">
            <RememberConflicts conflicts={conflicts.list} chosen={conflicts.chosen} onChoose={(shop, option) => setConflicts((c) => c && { ...c, chosen: { ...c.chosen, [shop]: option } })} />
            <div className="grid grid-cols-2 gap-2">
              <Button onClick={() => setConflicts(null)}>Cancel</Button>
              <Button variant="primary" disabled={conflicts.list.some((c) => !conflicts.chosen[c.shopKey])} onClick={() => void runImport(conflicts)}>
                Import {included.length}
              </Button>
            </div>
          </div>
        </Sheet>
      )}
      {imported && (
        <Sheet title="Import finished" onClose={() => setImported(null)}>
          <div data-testid="import-result" className="space-y-3">
            <p className="font-medium">
              {imported.result.created.length} added
              {imported.result.totals.length > 0 && ` · ${totalsText(imported.result.totals, group.currency)}`}
              {imported.result.skipped.length > 0 && ` · ${imported.result.skipped.length} skipped`}
              {imported.result.refused.length > 0 && ` · ${imported.result.refused.length} not added`}
            </p>
            {imported.result.refused.length > 0 && (
              <ul className="space-y-1 text-sm">
                {imported.result.refused.map((r) => (
                  <li key={r.row} data-testid="import-refused" className="break-words">
                    {imported.shops[r.row] ?? `Row ${r.row}`} · {refusalText(r.code)}
                  </li>
                ))}
              </ul>
            )}
            <Button variant="primary" className="w-full" onClick={() => setImported(null)}>
              Done
            </Button>
          </div>
        </Sheet>
      )}
      {bulk && (
        <Sheet title="Accept from your rules" onClose={() => bulk.step !== "busy" && setBulk(null)}>
          {bulk.step === "result" ? (
            <div data-testid="bulk-result" className="space-y-3">
              <p className="font-medium">
                {bulk.result.created.length} added
                {bulk.result.totals.length > 0 && ` · ${totalsText(bulk.result.totals, group.currency)}`}
              </p>
              {bulk.result.refused.length > 0 && (
                <div className="space-y-1">
                  <p className="text-sm text-muted">Left for you to review:</p>
                  <ul className="space-y-1 text-sm">
                    {bulk.result.refused.map((r) => (
                      <li key={r.row} data-testid="bulk-refused" className="break-words">
                        {bulk.shops[r.row] ?? `Row ${r.row}`} · {refusalText(r.code)}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
              <Button variant="primary" className="w-full" onClick={() => setBulk(null)}>
                Done
              </Button>
            </div>
          ) : (
            summary && (
              <div data-testid="bulk-confirm" className="space-y-3">
                <p>{bulkConfirmText(bulk.ids.length, summary.totals, group.currency)}</p>
                <p className="text-sm text-muted">Rows that may already be added by hand, and rows you changed yourself, are left out. Undo stays available per row.</p>
                {bulk.step === "error" && (
                  <p role="alert" className="break-words text-sm text-danger">
                    {bulk.error}
                  </p>
                )}
                <div className="grid grid-cols-2 gap-2">
                  <Button disabled={bulk.step === "busy"} onClick={() => setBulk(null)}>
                    Cancel
                  </Button>
                  <Button variant="primary" disabled={bulk.step === "busy"} onClick={() => runBulk(bulk.ids, bulk.shops)}>
                    Add {bulk.ids.length}
                  </Button>
                </div>
              </div>
            )
          )}
        </Sheet>
      )}
    </section>
  );
}
