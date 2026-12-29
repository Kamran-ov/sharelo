import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";

import { api, ApiError, type BankFormat, type Schemas, type BankUploadResult, type BulkResult, type CategoryNode, type GroupDetail, type ReviewList, type ReviewRow } from "../api";
import { useMe } from "../auth";
import { editableFormat, mismatchLines, type FormatRef, type MismatchData } from "../lib/bankFormats";
import { reviewState, serverMessage, uploadLine } from "../lib/bankImport";
import { useCategories } from "../lib/categories";
import { useMyBankFormats } from "./BankFormatsSettings";
import { kept } from "../lib/demo";

// Ticket 053: the bank page's upload, review list and bulk accept, shared by the phone page
// (`BankImport.tsx`) and the desktop table (`DesktopBankImport.tsx`). Since 060 an upload names
// one of MY formats; a file that does not match it offers "Edit format with this file".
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
  /** 060: `bank_format_mismatch` — the lines to show. */
  mismatch?: string[];
  /** The format the error lets the person edit with the chosen file. */
  editable?: FormatRef;
}

/** "Edit format with this file": the editor over the chosen file, then the upload again. */
export interface EditorState {
  format: BankFormat;
  file: File;
}

const FORMAT_KEY = "sharelo.bank.format";

function readFormat(): number | null {
  try {
    const v = Number(kept.getItem(FORMAT_KEY));
    return Number.isInteger(v) && v > 0 ? v : null;
  } catch {
    return null;
  }
}

function writeFormat(id: number): void {
  try {
    kept.setItem(FORMAT_KEY, String(id));
  } catch {
    // a blocked storage only loses the remembered choice
  }
}

export type ChosenResult = Schemas["ChosenResult"];

export const shopsOf = (rows: ReviewRow[]): Shops => Object.fromEntries(rows.map((r) => [r.id, r.merchant || r.description]));

export function useBankImport(group: GroupDetail) {
  const qc = useQueryClient();
  const [search, setSearch] = useSearchParams();
  const state = reviewState(search.get("state"));
  const tree = useCategories(group.id);
  const list = useQuery({
    queryKey: [...bankRowsKey(group.id), state],
    queryFn: () => api<ReviewList>("GET", `/groups/${group.id}/bank-rows/${state === "to_review" ? "" : `?state=${state}`}`),
  });
  const { data: me } = useMe();
  const formats = useMyBankFormats(!!me?.profile);
  const [upload, setUpload] = useState<UploadState>({ busy: false });
  const [editor, setEditor] = useState<EditorState | null>(null);
  const [chosenFormat, setChosenFormat] = useState<number | null>(readFormat);
  const [file, setFile] = useState<File | null>(null);
  const [fromDate, setFromDate] = useState("");
  // The remembered format only while it is still one of mine; else the first.
  const formatId = formats.data?.some((f) => f.id === chosenFormat) ? chosenFormat : (formats.data?.[0]?.id ?? null);
  const chooseFormat = (id: number) => {
    setChosenFormat(id);
    writeFormat(id);
    setUpload({ busy: false });
  };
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

  const showResult = async (res: BankUploadResult) => {
    setUpload({ busy: false, line: uploadLine(res) });
    setFile(null);
    await qc.invalidateQueries({ queryKey: bankRowsKey(group.id) });
    await qc.invalidateQueries({ queryKey: ["bank-formats"] });
  };

  /** Upload the chosen file with the chosen format. Nothing becomes an expense here: review decides. */
  const startUpload = async (fid = formatId, picked = file) => {
    if (fid === null || picked === null) return;
    const form = new FormData();
    form.append("file", picked);
    form.append("format", String(fid));
    if (fromDate) form.append("from_date", fromDate);
    setUpload({ busy: true });
    try {
      await showResult(await api<BankUploadResult>("POST", `/groups/${group.id}/bank-imports/`, form));
    } catch (e) {
      const editable = editableFormat(e) ?? undefined;
      if (e instanceof ApiError && e.code === "bank_format_mismatch") {
        setUpload({ busy: false, mismatch: mismatchLines(e.data as MismatchData), editable });
        return;
      }
      setUpload({ busy: false, error: errorText(e), editable });
    }
  };

  const pickFile = (picked: File) => {
    setFile(picked);
    setUpload({ busy: false });
  };

  /** "Edit format with this file": the stored format over the file the person chose. */
  const editWithFile = (ref: FormatRef) => {
    const format = formats.data?.find((f) => f.id === ref.id);
    if (!format || !file) {
      setUpload((u) => ({ ...u, error: "That bank format was deleted." }));
      return;
    }
    setEditor({ format, file });
  };

  /** After the editor saved: upload the same file again with the edited format. */
  const editorSaved = async () => {
    const was = editor;
    setEditor(null);
    if (was) await startUpload(was.format.id, was.file);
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

  /** 061: show a payment paid from several balances as its parts, or merge them back. */
  const splitPayment = async (rowId: number) => {
    await api("POST", `/groups/${group.id}/bank-rows/${rowId}/split`);
    await qc.invalidateQueries({ queryKey: bankRowsKey(group.id) });
  };
  const mergePayment = async (rowId: number) => {
    await api("POST", `/groups/${group.id}/bank-rows/${rowId}/merge`);
    await qc.invalidateQueries({ queryKey: bankRowsKey(group.id) });
  };

  return {
    state,
    tree,
    list,
    names,
    upload,
    setUpload,
    formats,
    formatId,
    chooseFormat,
    file,
    pickFile,
    startUpload,
    editor,
    setEditor,
    editWithFile,
    editorSaved,
    fromDate,
    setFromDate,
    bulk,
    setBulk,
    refreshAfterWrite,
    pickState,
    runBulk,
    openBulk,
    resolveChosen,
    splitPayment,
    mergePayment,
  };
}
