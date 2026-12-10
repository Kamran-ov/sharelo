import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";

import { api, ApiError, type BankFormat, type Schemas, type BankUploadResult, type BulkResult, type CategoryNode, type GroupDetail, type ReviewList, type ReviewRow } from "../api";
import { changedText, editableFormat, type FormatRef } from "../lib/bankFormats";
import { reviewState, serverMessage, uploadLine } from "../lib/bankImport";
import type { WizardMode } from "./BankFormatWizard";

// Ticket 053: the bank page's upload, format wizard, review list and bulk accept, shared by the
// phone page (`BankImport.tsx`, DOM unchanged) and the desktop table (`DesktopBankImport.tsx`).
// Per-row choices stay with each caller: the phone decides one card at a time, the desktop
// keeps drafts until Import.

/** A second tab or person decided the row first (409): say so in words, never a raw code. */
export const ALREADY_DECIDED = "Already decided elsewhere";

export const errorText = (e: unknown) => {
  if (e instanceof ApiError && e.code === "row_already_resolved") return ALREADY_DECIDED;
  if (e instanceof ApiError && e.code === "file_already_uploaded") return serverMessage(e.code, e.detail);
  return e instanceof ApiError ? e.detail || e.code : "Something went wrong";
};

export const bankRowsKey = (groupId: number) => ["bank-rows", groupId];

// `shops` is taken when the sheet opens: after the write the list refetches, and a refused row
// that someone else decided is no longer in it, but the summary must still name it.
export type Shops = Record<number, string>;
export type BulkSheet =
  | { step: "confirm"; ids: number[]; shops: Shops }
  | { step: "busy"; ids: number[]; shops: Shops }
  | { step: "result"; result: BulkResult; shops: Shops }
  | { step: "error"; ids: number[]; shops: Shops; error: string };

export interface UploadState {
  busy: boolean;
  line?: string;
  error?: string;
  readAs?: FormatRef;
  editable?: FormatRef;
  file?: File;
}

export interface WizardState {
  file: File;
  mode: WizardMode;
  stage: boolean;
}

export type ChosenResult = Schemas["ChosenResult"];

export const shopsOf = (rows: ReviewRow[]): Shops => Object.fromEntries(rows.map((r) => [r.id, r.merchant || r.description]));

export function useBankImport(group: GroupDetail) {
  const qc = useQueryClient();
  const [search, setSearch] = useSearchParams();
  const state = reviewState(search.get("state"));
  const tree = useQuery({ queryKey: ["categories"], queryFn: () => api<CategoryNode[]>("GET", "/categories/") });
  const list = useQuery({
    queryKey: [...bankRowsKey(group.id), state],
    queryFn: () => api<ReviewList>("GET", `/groups/${group.id}/bank-rows/${state === "to_review" ? "" : `?state=${state}`}`),
  });
  const [upload, setUpload] = useState<UploadState>({ busy: false });
  const [wizard, setWizard] = useState<WizardState | null>(null);
  const [opening, setOpening] = useState(false);
  const [fromDate, setFromDate] = useState("");
  const [bulk, setBulk] = useState<BulkSheet | null>(null);

  const names = useMemo(() => {
    const m = new Map<number, string>();
    for (const p of tree.data ?? []) for (const k of p.children) m.set(k.id, k.name);
    return m;
  }, [tree.data]);

  const refreshAfterWrite = () =>
    Promise.all([
      qc.invalidateQueries({ queryKey: bankRowsKey(group.id) }),
      qc.invalidateQueries({ queryKey: ["expenses", group.id] }),
      qc.invalidateQueries({ queryKey: ["balances", group.id] }),
      qc.invalidateQueries({ queryKey: ["shop-rules", group.id] }),
      qc.invalidateQueries({ queryKey: ["merchants", group.id] }),
    ]);

  const pickState = (next: string) => setSearch(next === "to_review" ? {} : { state: next }, { replace: true });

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

  /** 053 desktop Import: the included rows with the person's choices, one request; per-row refusals. */
  const resolveChosen = async (items: Record<string, unknown>[]) => {
    const result = await api<ChosenResult>("POST", `/groups/${group.id}/bank-rows/resolve-chosen`, { items });
    await refreshAfterWrite();
    return result;
  };

  const openBulk = (ids: number[], rows: ReviewRow[]) => setBulk({ step: "confirm", ids, shops: shopsOf(rows) });

  return {
    state,
    tree,
    list,
    names,
    upload,
    setUpload,
    wizard,
    setWizard,
    opening,
    fromDate,
    setFromDate,
    bulk,
    setBulk,
    refreshAfterWrite,
    pickState,
    onFile,
    editFormat,
    wizardDone,
    runBulk,
    openBulk,
    resolveChosen,
  };
}
