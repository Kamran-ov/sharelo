// Ticket 053: the bank review on desktop — one table of the pending rows, decided by one Import. The
// choices are saved on the server as they are made (064, `useRowDrafts`). Upload, list and bulk accept are the phone page's
// (`pages/useBankImport.ts`); every request body comes from `lib/bankImport.ts`.
import { sharingIds } from "../../lib/sharing";
import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useOutletContext } from "react-router-dom";

import type { GroupDetail, ReviewRow } from "../../api";
import DraftStatus from "../../components/DraftStatus";
import PaymentParts from "../../components/PaymentParts";
import RememberConflicts from "../../components/RememberConflicts";
import { Button, Chip } from "../../components/ui";
import {
  bulkConfirmText,
  chosenItem,
  dayMonth,
  decidedLine,
  canRemember,
  draftProblem,
  draftTriple,
  DRAFT_FILTERS,
  headerAction,
  includeState,
  includeTargets,
  withInclude,
  historyHint,
  isFlagged,
  keepChosenRemember,
  lastUploadNotice,
  matchesFilter,
  paymentAmount,
  refusalText,
  rememberChange,
  rememberConflicts,
  reviewOrder,
  skipHint,
  splitLabel,
  sumByCurrency,
  totalsText,
  type Decision,
  type Draft,
  type DraftFilter,
  type OutcomeContext,
  type RememberConflict,
  type ReviewState,
  type Triple,
} from "../../lib/bankImport";
import { formatMoney } from "../../lib/money";
import { errorText, shopsOf, useBankImport, type ChosenResult, type Shops } from "../../pages/useBankImport";
import CategoryCombo from "../ui/CategoryCombo";
import { labelMap } from "../../lib/categories";
import DataTable, { type Column } from "../ui/DataTable";
import Dialog from "../ui/Dialog";
import { hintsText, newValueText } from "../../lib/bankFormats";
import BankUploadForm from "../../pages/BankUploadForm";
import RefundLinkSheet from "../../pages/RefundLinkSheet";
import { useRowDrafts } from "../../pages/useRowDrafts";

const STATE_CHIPS: { state: ReviewState; label: string }[] = [
  { state: "to_review", label: "To review" },
  { state: "done", label: "Done" },
  { state: "skipped", label: "Skipped" },
];

const FLAG_CODES = new Set(["possibly_recorded", "possibly_reimported"]);
const SELECT = "h-8 rounded-sm border border-line bg-card px-2 text-sm text-ink";

const shopOf = (r: ReviewRow) => r.merchant || r.description;
const byDate = reviewOrder;
/** "0.00" rather than nothing when no row counts. */
const money = (rows: ReviewRow[], currency: string) => totalsText(sumByCurrency(rows), currency) || formatMoney(0);

export default function DesktopBankImport() {
  const group = useOutletContext<GroupDetail>();
  const bank = useBankImport(group);
  const { state, tree, list, bulk, setBulk } = bank;
  const [refund, setRefund] = useState<ReviewRow | null>(null);
  const solo = group.is_solo;
  const me = group.my_member_id ?? 0;
  const memberIds = sharingIds(group);
  const splits = list.data?.category_splits ?? {};

  const drafts = useRowDrafts(group.id, solo);
  const [conflicts, setConflicts] = useState<{ list: RememberConflict[]; chosen: Record<string, string> } | null>(null);
  const [filter, setFilter] = useState<DraftFilter>("all");
  const [reasons, setReasons] = useState<Record<number, string>>({});
  const [importing, setImporting] = useState(false);
  const [importError, setImportError] = useState<string | null>(null);
  const [result, setResult] = useState<{ result: ChosenResult; shops: Shops } | null>(null);

  const labels = useMemo(() => labelMap(tree.data ?? []), [tree.data]);
  const decidedView = state === "done" || state === "skipped";
  const all = useMemo(() => [...(list.data?.rows ?? [])].sort(byDate), [list.data]);
  const pending = useMemo(() => all.filter((r) => r.suggestion !== null), [all]);

  const draftOf = (r: ReviewRow): Draft => drafts.draftOf(r);
  const tripleOf = (r: ReviewRow): Triple | null => draftTriple(r, draftOf(r), splits, solo);
  const update = drafts.update;
  const outcome: OutcomeContext = { me, memberIds, categoryName: (id) => labels.get(id) ?? "" };

  const shown = pending.filter((r) => matchesFilter(r, draftOf(r), filter));
  // 062: the header box acts on every shown row (all table pages), `include` only.
  const headerState = includeState(shown, draftOf);
  const headerIncludes = headerAction(headerState);
  const headerTargets = includeTargets(shown, headerIncludes);
  const headerBox = useRef<HTMLInputElement>(null);
  useEffect(() => {
    if (headerBox.current) headerBox.current.indeterminate = headerState === "some";
  });
  const included = pending.filter((r) => draftOf(r).include);
  const adding = included.filter((r) => draftOf(r).decision !== "skip");
  const skipping = included.length - adding.length;
  const duplicates = pending.filter(isFlagged).length;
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
    const shown = included.map((r) => {
      const d = draftOf(r);
      // A Skip sends the decision only, so it needs no split.
      const triple = tripleOf(r) ?? { category: d.category, preset: "personal", params: {} };
      return chosenItem(r.id, d, triple, isFlagged(r));
    });
    const items = settled ? keepChosenRemember(shown, settled.list, settled.chosen) : shown;
    const shops = shopsOf(pending);
    setImporting(true);
    setImportError(null);
    try {
      const res = await drafts.duringImport(async () => {
        const done = await bank.resolveChosen(items);
        drafts.forget([...done.created.map((c) => c.row), ...done.skipped]);
        return done;
      });
      setReasons((old) => {
        const next = { ...old };
        for (const c of res.created) delete next[c.row];
        for (const id of res.skipped) delete next[id];
        for (const r of res.refused) next[r.row] = refusalText(r.code);
        return next;
      });
      // A row flagged after the page read stays, flagged and excluded, for a conscious choice.
      const flaggedNow = new Set(res.refused.filter((r) => FLAG_CODES.has(r.code)).map((r) => r.row));
      update(
        pending.filter((r) => flaggedNow.has(r.id)),
        () => ({ include: false }),
      );
      setResult({ result: res, shops });
    } catch (e) {
      setImportError(errorText(e));
    } finally {
      setImporting(false);
    }
  };

  const [reshaping, setReshaping] = useState<number | null>(null);
  /** 061: Split a merged payment into its parts, or merge them back; drafts stay by row id. */
  const reshape = async (r: ReviewRow, how: "split" | "merge") => {
    setReshaping(r.id);
    setReasons((old) => ({ ...old, [r.id]: "" }));
    try {
      await (how === "split" ? bank.splitPayment(r.id) : bank.mergePayment(r.id));
    } catch (e) {
      setReasons((old) => ({ ...old, [r.id]: errorText(e) }));
    } finally {
      setReshaping(null);
    }
  };
  const notice = lastUploadNotice(list.data?.last_upload);

  const decisions: { decision: Decision; label: string }[] = solo
    ? [
        { decision: "personal", label: "Personal" },
        { decision: "skip", label: "Skip" },
      ]
    : [
        { decision: "shared", label: "Shared" },
        { decision: "personal", label: "Personal" },
        { decision: "skip", label: "Skip" },
      ];

  const columns: Column<ReviewRow>[] = [
    {
      id: "include",
      header: "Include",
      headerCell: (
        <label className="inline-flex items-center gap-2">
          <input
            ref={headerBox}
            type="checkbox"
            className="size-4"
            data-testid="include-all"
            aria-label={headerIncludes ? "Include all shown rows" : "Exclude all shown rows"}
            checked={headerState === "all"}
            disabled={headerTargets.length === 0}
            onChange={() => update(headerTargets, (d) => withInclude(d, headerIncludes))}
          />
          <span aria-hidden="true">Include</span>
        </label>
      ),
      width: "6rem",
      cell: (r) => (
        <input
          type="checkbox"
          className="size-4"
          aria-label={`Include ${shopOf(r)}`}
          checked={draftOf(r).include}
          onClick={(e) => e.stopPropagation()}
          onChange={(e) => update([r], () => ({ include: e.target.checked }))}
        />
      ),
    },
    { id: "date", header: "Date", width: "7rem", sortValue: (r) => r.date, cell: (r) => <span className="whitespace-nowrap tabular-nums">{r.date}</span> },
    {
      id: "bank",
      header: "Bank text",
      cell: (r) => (
        <span className="block min-w-0">
          <span className="block break-words">{r.description}</span>
          {r.merchant && r.merchant !== r.description && <span className="block break-words text-xs text-muted">{r.merchant}</span>}
          {r.direction === "in" && (
            <span data-testid="money-in-badge" className="mt-1 inline-block rounded-pill bg-highlight-soft px-2 text-xs font-medium">
              Money in
            </span>
          )}
          {r.hints.length > 0 && (
            <span data-testid="row-hints" className="block break-words text-xs text-muted">
              {hintsText(r.hints)}
            </span>
          )}
          {newValueText(r.new_values) && (
            <span data-testid="new-value" className="mt-1 inline-block break-words rounded-pill bg-highlight-soft px-2 text-xs font-medium">
              {newValueText(r.new_values)}
            </span>
          )}
          {r.payment && (
            <span className="block" onClick={(e) => e.stopPropagation()}>
              <PaymentParts compact payment={r.payment} pending busy={reshaping !== null || importing} onSplit={() => void reshape(r, "split")} onMerge={() => void reshape(r, "merge")} />
            </span>
          )}
        </span>
      ),
    },
    {
      id: "amount",
      header: "Amount",
      width: "8rem",
      align: "end",
      sortValue: (r) => r.amount_cents,
      cell: (r) => {
        if (r.payment?.merged) {
          const shown = paymentAmount(r, group.currency);
          return (
            <span data-testid="row-amount" className="block">
              {shown.main}
              {shown.converted && <span className="block text-xs text-muted">= {shown.converted}</span>}
            </span>
          );
        }
        return (
          <>
            {formatMoney(r.amount_cents)}
            {r.currency !== group.currency && <span className="ml-1 text-xs text-muted">{r.currency}</span>}
          </>
        );
      },
    },
    {
      id: "category",
      header: "Category",
      width: "14rem",
      edit: { kind: "category", value: (r) => draftOf(r).category, label: (r) => `Category of ${shopOf(r)}`, save: async (r, v) => update([r], () => ({ category: Number(v) })) },
      cell: (r) => {
        const d = draftOf(r);
        const hint = r.suggestion && !r.suggestion.skip_reason && d.category === r.suggestion.category ? historyHint(r.suggestion) : null;
        return (
          <span className="block text-left">
            <span className="block break-words">{labels.get(d.category) ?? r.suggestion?.category_name}</span>
            {hint && <span className="block text-xs text-muted">{hint}</span>}
          </span>
        );
      },
    },
    {
      id: "description",
      header: "Description",
      width: "14rem",
      edit: { kind: "text", value: (r) => draftOf(r).description, label: (r) => `Description of ${shopOf(r)}`, save: async (r, v) => update([r], () => ({ description: String(v) })) },
      cell: (r) => <span className="block break-words text-left">{draftOf(r).description || <span className="text-muted">No description</span>}</span>,
    },
    {
      id: "split",
      header: "Split",
      width: "12rem",
      cell: (r) => {
        const d = draftOf(r);
        const triple = tripleOf(r);
        return (
          <span className="flex flex-wrap items-center gap-2">
            <select
              aria-label={`Split for ${shopOf(r)}`}
              className={SELECT}
              value={d.decision}
              onClick={(e) => e.stopPropagation()}
              onChange={(e) => update([r], () => ({ decision: e.target.value as Decision }))}
            >
              {(r.direction === "in" ? decisions.filter((o) => o.decision === "skip") : decisions).map((o) => (
                <option key={o.decision} value={o.decision}>
                  {o.label}
                </option>
              ))}
            </select>
            {d.decision === "skip" && skipHint(r.suggestion) && (
              <span data-testid="skip-hint" className="text-xs text-muted">
                {skipHint(r.suggestion)}
              </span>
            )}
            {d.decision === "shared" && (
              <span data-testid="split-label" className={`text-xs ${triple ? "text-muted" : "text-danger"}`}>
                {triple ? splitLabel(triple.preset, triple.params, me, memberIds) : "No shared split"}
              </span>
            )}
          </span>
        );
      },
    },
    {
      id: "flag",
      header: "Flag",
      width: "13rem",
      cell: (r) => {
        const problem = draftProblem(draftOf(r), tripleOf(r));
        return (
          <span className="block min-w-0 text-xs">
            {r.possibly_recorded ? (
              <span className="block" data-testid="flag-recorded">
                Possibly added by hand:{" "}
                <Link className="text-primary underline" to={`/g/${group.id}/expenses#expense-${r.possibly_recorded.expense}`} onClick={(e) => e.stopPropagation()}>
                  {r.possibly_recorded.description} · {dayMonth(r.possibly_recorded.date)}
                </Link>
              </span>
            ) : r.possibly_reimported ? (
              <span className="block" data-testid="flag-reimported">
                Maybe imported before · {dayMonth(r.possibly_reimported.date)}
              </span>
            ) : null}
            {r.direction === "in" && (
              <button type="button" className="block text-primary underline" data-testid="refund-link" onClick={(e) => { e.stopPropagation(); setRefund(r); }}>
                Link to an expense…
              </button>
            )}
            {reasons[r.id] && (
              <span className="block text-danger" data-testid="refused-reason">
                Not added: {reasons[r.id]}
              </span>
            )}
            {problem && <span className="block text-danger">{problem}</span>}
          </span>
        );
      },
    },
    {
      id: "remember",
      header: "Remember",
      width: "11rem",
      cell: (r) => {
        const d = draftOf(r);
        const change = rememberChange(r, d, tripleOf(r), outcome);
        return (
          <span className="block min-w-0 text-xs">
            <label className="flex items-start gap-2" onClick={(e) => e.stopPropagation()}>
              <input
                type="checkbox"
                className="size-4 shrink-0"
                aria-label={d.decision === "skip" ? `Always skip ${shopOf(r)}` : `Remember ${shopOf(r)}`}
                checked={d.remember}
                disabled={!canRemember(r)}
                onChange={(e) => update([r], () => ({ remember: e.target.checked }))}
              />
              {d.decision === "skip" && canRemember(r) && <span className="min-w-0 break-words text-muted">Always skip ‘{r.shop_key}’</span>}
            </label>
            {change && (
              <span data-testid="remember-change" className="block break-words">
                {change}
              </span>
            )}
            {inConflict.has(r.id) && (
              <span data-testid="remember-conflict" className="block break-words text-danger">
                Other rows of this shop remember something else.
              </span>
            )}
          </span>
        );
      },
    },
  ];

  const decidedColumns: Column<ReviewRow>[] = [
    { id: "date", header: "Date", width: "7rem", sortValue: (r) => r.date, cell: (r) => <span className="whitespace-nowrap tabular-nums">{r.date}</span> },
    { id: "bank", header: "Bank text", cell: (r) => <span className="block break-words">{shopOf(r)}</span> },
    { id: "amount", header: "Amount", width: "8rem", align: "end", sortValue: (r) => r.amount_cents, cell: (r) => `${formatMoney(r.amount_cents)}${r.currency !== group.currency ? ` ${r.currency}` : ""}` },
    { id: "result", header: "Result", cell: (r) => <span className="block break-words">{decidedLine(r.status ?? "pending", r.result, r.skip_reason)}</span> },
  ];

  const bulkSummary = list.data?.bulk;
  const bulkIds = pending.filter((r) => r.bulk_eligible).map((r) => r.id);
  const showAccept = !decidedView && bulkSummary && bulkSummary.count > 0 && bulkIds.length === bulkSummary.count;

  const loading = (list.isPending || tree.isPending) && !list.isError && !tree.isError;
  const loadError = list.isError ? list.error : tree.isError ? tree.error : undefined;
  const retry = () => [list, tree].filter((q) => q.isError).forEach((q) => void q.refetch());

  return (
    <section data-desktop-screen="bank-import" className="flex flex-col gap-4" aria-label="Import bank file">
      <h2 className="font-heading text-lg font-semibold">Import bank file</h2>

      <BankUploadForm group={group} bank={bank} desktop />

      <div className="flex flex-wrap items-center gap-2">
        <div role="group" aria-label="Filter bank rows" className="flex flex-wrap gap-2">
          {STATE_CHIPS.map((c) => (
            <Chip key={c.state} data-testid={`chip-${c.state}`} selected={state === c.state || (!decidedView && c.state === "to_review")} onClick={() => bank.pickState(c.state)}>
              {c.label}
              {list.data && <span className="text-muted">{list.data.counts[c.state]}</span>}
            </Chip>
          ))}
        </div>
        {!decidedView && list.isSuccess && (
          <div role="group" aria-label="Show rows" className="flex flex-wrap gap-2 border-l border-line pl-3">
            {DRAFT_FILTERS.map((f) => (
              <Chip key={f.filter} data-testid={`filter-${f.filter}`} selected={filter === f.filter} onClick={() => setFilter(f.filter)}>
                {f.label}
                <span className="text-muted">{pending.filter((r) => matchesFilter(r, draftOf(r), f.filter)).length}</span>
              </Chip>
            ))}
          </div>
        )}
        {showAccept && (
          <Button className="ml-auto" data-testid="bulk-accept" onClick={() => drafts.beforeBulk(() => bank.openBulk(bulkIds, pending))}>
            Accept all suggestions ({bulkSummary.count})
          </Button>
        )}
      </div>

      {notice && (
        <p data-testid="last-upload" role="status" className="break-words rounded-md bg-highlight-soft p-3 text-sm">
          {notice}
        </p>
      )}

      {!decidedView && list.isSuccess && (
        <div role="region" aria-label="Import summary" className="sticky top-(--topbar-height) z-20 flex flex-col gap-1 rounded-card border border-line bg-card p-3">
          <div className="flex flex-wrap items-center gap-3">
            <p data-testid="import-summary" className="min-w-0 flex-1 text-sm">
              {pending.length} rows · {money(pending, group.currency)} total · {adding.length} to import ({money(adding, group.currency)})
              {skipping > 0 && ` · ${skipping} to skip`} · {duplicates} duplicates
            </p>
            <Button variant="primary" data-testid="import-chosen" disabled={importing || included.length === 0 || problems.length > 0} onClick={startImport}>
              {importing ? "Importing…" : `Import ${included.length}`}
            </Button>
          </div>
          <div className="text-xs text-muted">
            Your choices are saved as you make them. Excluded rows stay here for later. <DraftStatus save={drafts.save} onRetry={() => void drafts.flush()} />
            {problems.length > 0 && <span className="text-danger"> {problems.length} included rows need a fix first.</span>}
          </div>
          {importError && (
            <p role="alert" className="break-words text-sm text-danger">
              {importError}
            </p>
          )}
        </div>
      )}

      {decidedView ? (
        <DataTable label="Decided bank rows" rows={all} rowKey={(r) => r.id} columns={decidedColumns} loading={loading} error={loadError} onRetry={retry} emptyText="Nothing here." rowLabel={shopOf} />
      ) : (
        <DataTable
          label="Bank rows to review"
          rows={shown}
          rowKey={(r) => r.id}
          columns={columns}
          loading={loading}
          error={loadError}
          onRetry={retry}
          emptyText={pending.length > 0 ? "No row matches this filter." : "Nothing to review."}
          selectable
          selectHeader="Select"
          tree={tree.data}
          rowLabel={(r) => `${shopOf(r)} ${r.date}`}
          bulkActions={(selected) => (
            <>
              <div className="w-64">
                <CategoryCombo tree={tree.data ?? []} value={null} label="Set category" className={`${SELECT} w-full`} onChange={(id) => update(selected, () => ({ category: id }))} />
              </div>
              <Button className="min-h-9 text-sm" onClick={() => update(selected, () => ({ decision: "personal" }))}>
                Mark personal
              </Button>
              {!solo && (
                <Button className="min-h-9 text-sm" onClick={() => update(selected, () => ({ decision: "shared" }))}>
                  Mark shared
                </Button>
              )}
              <Button className="min-h-9 text-sm" onClick={() => update(selected, () => ({ include: true }))}>
                Include
              </Button>
              <Button className="min-h-9 text-sm" onClick={() => update(selected, () => ({ include: false }))}>
                Exclude (keep for later)
              </Button>
              <Button className="min-h-9 text-sm" onClick={() => update(selected, () => ({ remember: true }))}>
                Remember
              </Button>
              <Button className="min-h-9 text-sm" onClick={() => update(selected, () => ({ remember: false }))}>
                Forget
              </Button>
            </>
          )}
        />
      )}

      {refund && (
        <RefundLinkSheet
          group={group}
          row={refund}
          desktop
          onClose={() => setRefund(null)}
          onLinked={async () => {
            setRefund(null);
            await bank.refreshAfterWrite();
          }}
        />
      )}
      {conflicts && (
        <Dialog
          title="Which one should be remembered?"
          confirmLabel={`Import ${included.length}`}
          busy={conflicts.list.some((c) => !conflicts.chosen[c.shopKey])}
          onConfirm={() => void runImport(conflicts)}
          onCancel={() => setConflicts(null)}
        >
          <RememberConflicts conflicts={conflicts.list} chosen={conflicts.chosen} onChoose={(shop, option) => setConflicts((c) => c && { ...c, chosen: { ...c.chosen, [shop]: option } })} />
        </Dialog>
      )}
      {result && (
        <Dialog title="Import finished" onCancel={() => setResult(null)}>
          <div data-testid="import-result" className="space-y-2">
            <p className="font-medium">
              {result.result.created.length} added
              {result.result.totals.length > 0 && ` · ${totalsText(result.result.totals, group.currency)}`}
              {result.result.skipped.length > 0 && ` · ${result.result.skipped.length} skipped`}
              {result.result.refused.length > 0 && ` · ${result.result.refused.length} not added`}
            </p>
            {result.result.refused.length > 0 && (
              <ul className="space-y-1 text-sm">
                {result.result.refused.map((r) => (
                  <li key={r.row} data-testid="import-refused" className="break-words">
                    {result.shops[r.row] ?? `Row ${r.row}`} · {refusalText(r.code)}
                  </li>
                ))}
              </ul>
            )}
          </div>
        </Dialog>
      )}

      {bulk && bulk.step !== "result" && bulkSummary && (
        <Dialog
          title="Accept from your rules"
          confirmLabel={`Add ${bulk.ids.length}`}
          busy={bulk.step === "busy"}
          onConfirm={() => void bank.runBulk(bulk.ids, bulk.shops)}
          onCancel={() => bulk.step !== "busy" && setBulk(null)}
        >
          <div data-testid="bulk-confirm" className="space-y-2">
            <p>{bulkConfirmText(bulk.ids.length, bulkSummary.totals, group.currency)}</p>
            <p className="text-sm text-muted">Rows that may already be added by hand, and rows you changed yourself, are left out.</p>
            {bulk.step === "error" && (
              <p role="alert" className="break-words text-sm text-danger">
                {bulk.error}
              </p>
            )}
          </div>
        </Dialog>
      )}
      {bulk && bulk.step === "result" && (
        <Dialog title="Accept from your rules" onCancel={() => setBulk(null)}>
          <div data-testid="bulk-result" className="space-y-2">
            <p className="font-medium">
              {bulk.result.created.length} added
              {bulk.result.totals.length > 0 && ` · ${totalsText(bulk.result.totals, group.currency)}`}
            </p>
            {bulk.result.refused.length > 0 && (
              <ul className="space-y-1 text-sm">
                {bulk.result.refused.map((r) => (
                  <li key={r.row} data-testid="bulk-refused" className="break-words">
                    {bulk.shops[r.row] ?? `Row ${r.row}`} · {refusalText(r.code)}
                  </li>
                ))}
              </ul>
            )}
          </div>
        </Dialog>
      )}
    </section>
  );
}
