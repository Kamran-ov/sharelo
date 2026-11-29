import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { Link, useOutletContext, useSearchParams } from "react-router-dom";

import { api, ApiError, type BankFormat, type BankUploadResult, type BulkResult, type CategoryNode, type GroupDetail, type ReviewList, type ReviewRow } from "../api";
import Sheet from "../components/Sheet";
import { Button, Chip, LoadFailure, LoadingBlock } from "../components/ui";
import { changedText, editableFormat, type FormatRef } from "../lib/bankFormats";
import { formatMoney } from "../lib/money";
import BankFormatWizard, { type WizardMode } from "./BankFormatWizard";
import {
  bulkConfirmText,
  bulkLabel,
  decidedLine,
  decisionButtons,
  flagLine,
  historyHint,
  refusalText,
  reimportLine,
  resolveBody,
  resultLine,
  REVIEW_CHIPS,
  reviewState,
  rowChoice,
  serverMessage,
  splitLabel,
  totalsText,
  uploadLine,
  type Decision,
  type Params,
} from "../lib/bankImport";

interface Done {
  row: ReviewRow;
  line: string;
}

/** A second tab or person decided the row first (409): say so in words, never a raw code. */
export const ALREADY_DECIDED = "Already decided elsewhere";

const errorText = (e: unknown) => {
  if (e instanceof ApiError && e.code === "row_already_resolved") return ALREADY_DECIDED;
  if (e instanceof ApiError && e.code === "file_already_uploaded") return serverMessage(e.code, e.detail);
  return e instanceof ApiError ? e.detail || e.code : "Something went wrong";
};

export const bankRowsKey = (groupId: number) => ["bank-rows", groupId];

// `shops` is taken when the sheet opens: after the write the list refetches, and a refused row
// that someone else decided is no longer in it, but the summary must still name it.
type Shops = Record<number, string>;
type BulkSheet =
  | { step: "confirm"; ids: number[]; shops: Shops }
  | { step: "busy"; ids: number[]; shops: Shops }
  | { step: "result"; result: BulkResult; shops: Shops }
  | { step: "error"; ids: number[]; shops: Shops; error: string };

export default function BankImport() {
  const group = useOutletContext<GroupDetail>();
  const qc = useQueryClient();
  const me = group.my_member_id ?? 0;
  const memberIds = group.members.map((m) => m.id);
  const solo = group.is_solo;
  const [search, setSearch] = useSearchParams();
  const state = reviewState(search.get("state"));
  const tree = useQuery({ queryKey: ["categories"], queryFn: () => api<CategoryNode[]>("GET", "/categories/") });
  const list = useQuery({
    queryKey: [...bankRowsKey(group.id), state],
    queryFn: () => api<ReviewList>("GET", `/groups/${group.id}/bank-rows/${state === "to_review" ? "" : `?state=${state}`}`),
  });
  const [upload, setUpload] = useState<{ busy: boolean; line?: string; error?: string; readAs?: FormatRef; editable?: FormatRef; file?: File }>({ busy: false });
  const [wizard, setWizard] = useState<{ file: File; mode: WizardMode; stage: boolean } | null>(null);
  const [opening, setOpening] = useState(false);
  const [fromDate, setFromDate] = useState("");
  const [chosen, setChosen] = useState<Record<number, number>>({});
  const [remember, setRemember] = useState<Record<number, boolean>>({});
  const [texts, setTexts] = useState<Record<number, string>>({});
  const [errors, setErrors] = useState<Record<number, string>>({});
  const [done, setDone] = useState<Record<number, Done>>({});
  const [addAnyway, setAddAnyway] = useState<Record<number, boolean>>({});
  const [busy, setBusy] = useState<number | null>(null);
  const [bulk, setBulk] = useState<BulkSheet | null>(null);

  const names = useMemo(() => {
    const m = new Map<number, string>();
    for (const p of tree.data ?? []) for (const k of p.children) m.set(k.id, k.name);
    return m;
  }, [tree.data]);

  const rows = useMemo(() => {
    const byId = new Map<number, ReviewRow>();
    for (const r of list.data?.rows ?? []) byId.set(r.id, r);
    // Rows decided in this visit stay where they were, with their Undo, until the chip changes.
    for (const d of Object.values(done)) byId.set(d.row.id, d.row);
    const ordered = [...byId.values()];
    if (state === "done" || state === "skipped") return ordered;
    return ordered.sort((a, b) => (a.date === b.date ? a.id - b.id : a.date < b.date ? -1 : 1));
  }, [list.data, done, state]);

  const refreshAfterWrite = () =>
    Promise.all([
      qc.invalidateQueries({ queryKey: bankRowsKey(group.id) }),
      qc.invalidateQueries({ queryKey: ["expenses", group.id] }),
      qc.invalidateQueries({ queryKey: ["balances", group.id] }),
      qc.invalidateQueries({ queryKey: ["shop-rules", group.id] }),
      qc.invalidateQueries({ queryKey: ["merchants", group.id] }),
    ]);

  const pickState = (next: string) => {
    setDone({});
    setSearch(next === "to_review" ? {} : { state: next }, { replace: true });
  };

  const showResult = async (res: BankUploadResult, file: File) => {
    const b = res.batch;
    setUpload({ busy: false, line: uploadLine(b.rows_created ?? 0, b.rows_skipped ?? 0, res.ignored, res.before_start), readAs: res.format ?? undefined, file });
    await qc.invalidateQueries({ queryKey: bankRowsKey(group.id) });
  };

  const onFile = async (file: File | undefined) => {
    if (!file) return;
    const form = new FormData();
    form.append("file", file);
    if (fromDate) form.append("from_date", fromDate);
    setUpload({ busy: true });
    try {
      await showResult(await api<BankUploadResult>("POST", `/groups/${group.id}/bank-imports/`, form), file);
    } catch (e) {
      // 042: a bank we do not know opens the wizard instead of an error.
      if (e instanceof ApiError && e.code === "unknown_bank_format") {
        setUpload({ busy: false });
        setWizard({ file, mode: { kind: "create" }, stage: true });
        return;
      }
      const editable = editableFormat(e) ?? undefined;
      const text = e instanceof ApiError && e.code === "bank_format_changed" ? changedText(e.data) : errorText(e);
      setUpload({ busy: false, error: text, editable, file });
    }
  };

  /** "Edit format" / "change": the stored format over the file the user just picked. */
  // `stage`: after a refused upload, saving uploads the file; "change" after a recognised upload
  // only edits the format for the next uploads (plan Q3: staged rows stay as they are).
  const editFormat = async (ref: FormatRef, file: File, stage: boolean) => {
    setOpening(true);
    try {
      const all = await api<BankFormat[]>("GET", `/groups/${group.id}/bank-formats/`);
      const format = all.find((f) => f.id === ref.id);
      if (!format) {
        setUpload((u) => ({ ...u, error: "That bank format was deleted." }));
        return;
      }
      setWizard({ file, mode: { kind: "edit", format }, stage });
    } catch (e) {
      setUpload((u) => ({ ...u, error: errorText(e) }));
    } finally {
      setOpening(false);
    }
  };

  const wizardDone = async (res: BankUploadResult | null) => {
    const file = wizard?.file;
    setWizard(null);
    if (res && file) await showResult(res, file);
    else setUpload((u) => ({ ...u, line: "Format saved: your next upload from this bank uses it." }));
  };

  const failed = async (row: ReviewRow, e: unknown) => {
    setErrors((x) => ({ ...x, [row.id]: errorText(e) }));
    if (e instanceof ApiError && e.code === "row_already_resolved") await qc.invalidateQueries({ queryKey: bankRowsKey(group.id) });
  };

  const decide = async (row: ReviewRow, decision: Decision) => {
    if (!row.suggestion) return;
    const triple = rowChoice(row.suggestion, list.data?.category_splits ?? {}, chosen[row.id], solo);
    if (!triple) return;
    const label = splitLabel(triple.preset, triple.params, me, memberIds);
    const description = (texts[row.id] ?? row.suggestion.description).trim();
    if (decision !== "skip" && !description) {
      setErrors((x) => ({ ...x, [row.id]: "Add a description" }));
      return;
    }
    setBusy(row.id);
    setErrors((e) => ({ ...e, [row.id]: "" }));
    try {
      await api("POST", `/groups/${group.id}/bank-rows/${row.id}/resolve`, resolveBody(decision, triple, decision !== "skip" && !!remember[row.id], decision === "skip" ? undefined : description));
      setDone((d) => ({ ...d, [row.id]: { row, line: resultLine(decision, names.get(triple.category) ?? "", label, decision === "skip" ? undefined : description, solo) } }));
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

  const runBulk = async (ids: number[], shops: Shops) => {
    setBulk({ step: "busy", ids, shops });
    try {
      const result = await api<BulkResult>("POST", `/groups/${group.id}/bank-rows/resolve-suggested`, { row_ids: ids });
      setBulk({ step: "result", result, shops });
      await refreshAfterWrite();
    } catch (e) {
      setBulk({ step: "error", ids, shops, error: errorText(e) });
    }
  };

  const openBulk = (ids: number[]) => setBulk({ step: "confirm", ids, shops: Object.fromEntries(rows.map((r) => [r.id, r.merchant || r.description])) });

  const summary = list.data?.bulk;
  // Exactly the rows the server counted in `bulk`: the confirm restates what is sent.
  const bulkIds = (list.data?.rows ?? []).filter((r) => r.bulk_eligible && !done[r.id]).map((r) => r.id);
  const showBulk = (state === "to_review" || state === "suggested") && summary && summary.count > 0 && bulkIds.length === summary.count;

  return (
    <section className="space-y-4 px-5 pb-4">
      <div className="flex items-center justify-between gap-2">
        <h2 className="font-heading text-lg font-semibold">Import bank file</h2>
        <Link to={`/g/${group.id}/expenses`} className="min-h-11 content-center text-sm text-primary">
          Back to expenses
        </Link>
      </div>
      <label className="block space-y-1">
        <span className="text-sm text-muted">Revolut or Wise statement, or any bank’s CSV</span>
        <input type="file" accept=".csv,text/csv" disabled={upload.busy} className="block w-full text-sm" onChange={(e) => onFile(e.target.files?.[0])} />
      </label>
      <label className="block space-y-1">
        <span className="text-sm text-muted">Import from (optional): older rows are left out</span>
        <input
          type="date"
          data-testid="from-date"
          value={fromDate}
          disabled={upload.busy}
          className="min-h-11 rounded-md border border-line bg-card px-3 text-sm"
          onChange={(e) => setFromDate(e.target.value)}
        />
      </label>
      {upload.line && <p data-testid="upload-result" className="text-sm text-muted">{upload.line}</p>}
      {upload.readAs && upload.file && (
        <p data-testid="read-as" className="text-sm text-muted">
          Read as {upload.readAs.name} ·{" "}
          <button type="button" className="min-h-11 text-primary" disabled={opening} onClick={() => void editFormat(upload.readAs!, upload.file!, false)}>
            change
          </button>
        </p>
      )}
      {upload.error && (
        <p role="alert" data-testid="upload-error" className="break-words text-sm text-danger">
          {upload.error}
        </p>
      )}
      {upload.editable && upload.file && (
        <Button data-testid="edit-format" disabled={opening} onClick={() => void editFormat(upload.editable!, upload.file!, true)}>
          Edit format
        </Button>
      )}
      {wizard && (
        <BankFormatWizard group={group} file={wizard.file} mode={wizard.mode} stage={wizard.stage} fromDate={fromDate} onDone={(r) => void wizardDone(r)} onClose={() => setWizard(null)} />
      )}
      <div role="group" aria-label="Filter bank rows" className="flex flex-wrap gap-2">
        {REVIEW_CHIPS.map((c) => (
          <Chip key={c.state} data-testid={`chip-${c.state}`} selected={state === c.state} onClick={() => pickState(c.state)}>
            {c.label}
            {list.data && <span className="text-muted">{list.data.counts[c.state]}</span>}
          </Chip>
        ))}
      </div>
      {showBulk && (
        <Button variant="primary" data-testid="bulk-accept" className="w-full" disabled={busy !== null} onClick={() => openBulk(bulkIds)}>
          {bulkLabel(summary.count, summary.totals, group.currency)}
        </Button>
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
      {list.isSuccess && rows.length === 0 && <p className="text-muted">{state === "to_review" ? "Nothing to review." : "Nothing here."}</p>}
      <ul className="space-y-3">
        {rows.map((row) => {
          const finished = done[row.id];
          const shop = row.merchant || row.description;
          const amount = (
            <span className="shrink-0 content-center pt-2">
              {formatMoney(row.amount_cents)} {row.currency}
            </span>
          );
          if (finished || !row.suggestion) {
            const line = finished ? finished.line : decidedLine(row.status ?? "pending", row.result);
            return (
              <li key={row.id} data-testid="bank-row" className="rounded-card border border-line bg-card p-3">
                <div className="flex items-start justify-between gap-2">
                  <span className="min-w-0 break-words font-medium">{shop}</span>
                  {amount}
                </div>
                <div className="text-sm text-muted">{row.date}</div>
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
          const s = row.suggestion;
          const triple = rowChoice(s, list.data?.category_splits ?? {}, chosen[row.id], solo);
          const label = triple ? splitLabel(triple.preset, triple.params as Params, me, memberIds) : "";
          const text = texts[row.id] ?? s.description;
          const hint = historyHint(s);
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
                    onChange={(e) => setTexts((t) => ({ ...t, [row.id]: e.target.value }))}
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
                      onChange={(e) => setChosen((c) => ({ ...c, [row.id]: Number(e.target.value) }))}
                    >
                      {(tree.data ?? []).map((p) => (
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
                        className={`min-h-12 rounded-md border text-md capitalize ${d === s.decision ? "border-highlight bg-highlight-soft font-semibold" : "border-line bg-card"}`}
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
                      checked={!!remember[row.id]}
                      onChange={(e) => setRemember((r) => ({ ...r, [row.id]: e.target.checked }))}
                    />
                    <span>Remember for this shop</span>
                  </label>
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
                <p className="text-sm text-muted">Rows that may already be added by hand are left out. Undo stays available per row.</p>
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
