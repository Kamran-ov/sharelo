// Ticket 060: the bank format editor's state and requests, shared by the phone and desktop
// layouts of `BankFormatEditor.tsx`. A format is the person's own (`/api/bank-formats/`); saving
// never imports anything.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";

import { api, ApiError, type BankFormat, type BankPreview, type BankSniff } from "../api";
import { useHoldLayout } from "../desktop/useIsDesktop";
import { columnDiff, fileKey, mappingBody, mappingFromFormat, mappingFromSniff, missingFields, saveBlockers, sniffNames, type MappingState } from "../lib/bankFormats";

export type EditorMode = { kind: "create" } | { kind: "edit"; format: BankFormat };

export interface EditorProps {
  mode: EditorMode;
  /** A file to start from: the import page's "Edit format with this file". */
  initialFile?: File | null;
  onSaved: (format: BankFormat) => void;
  onCancel: () => void;
}

export const bankFormatsKey = ["bank-formats"];
const PREVIEW_DEBOUNCE_MS = 400;

const errorText = (e: unknown) => (e instanceof ApiError ? e.detail || e.code : "Something went wrong");

/** The body after it stayed unchanged for a moment: the live preview follows the mapping, not each click. */
function useDebounced(value: string, ms: number): string {
  const [settled, setSettled] = useState(value);
  useEffect(() => {
    const t = window.setTimeout(() => setSettled(value), ms);
    return () => window.clearTimeout(t);
  }, [value, ms]);
  return settled;
}

export function useBankFormatEditor({ mode, initialFile = null, onSaved }: EditorProps) {
  const qc = useQueryClient();
  useHoldLayout();
  const editing = mode.kind === "edit" ? mode.format : null;
  const [name, setName] = useState(editing?.name ?? "");
  const [file, setFile] = useState<File | null>(initialFile);
  const [sheet, setSheet] = useState("");
  const [encoding, setEncoding] = useState(editing?.mapping.encoding ?? "");
  const [delimiter, setDelimiter] = useState("");
  const [headerRow, setHeaderRow] = useState<number | null>(null);
  // Edit without a file: the stored settings over the stored columns (no preview possible).
  const [state, setState] = useState<MappingState | null>(editing ? mappingFromFormat(editing, editing.columns) : null);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);

  const sniff = useQuery({
    queryKey: ["bank-sniff", file ? fileKey(file) : "", sheet, encoding, delimiter, headerRow, editing?.id ?? 0],
    queryFn: () => {
      const form = new FormData();
      form.append("file", file!);
      if (sheet) form.append("sheet", sheet);
      if (encoding) form.append("encoding", encoding);
      if (delimiter) form.append("delimiter", delimiter);
      if (headerRow !== null) form.append("header_row", String(headerRow));
      if (editing) form.append("format", String(editing.id));
      return api<BankSniff>("POST", "/bank-formats/sniff", form);
    },
    enabled: file !== null,
    retry: false,
    staleTime: Infinity,
  });

  // A new sample (or a changed file setting) restarts the mapping: from the guesses when
  // creating, from the stored settings over the sample's columns when editing. Re-renders never
  // reset what the person picked.
  const lastSniff = useRef<BankSniff | null>(null);
  useEffect(() => {
    const data = sniff.data;
    if (!data || data === lastSniff.current) return;
    lastSniff.current = data;
    const names = sniffNames(data);
    setState(editing ? mappingFromFormat(editing, names, data.file_type, data.sheet, data.delimiter) : { ...mappingFromSniff(data), encoding });
    if (data.sheet && !sheet) setSheet(data.sheet);
  }, [sniff.data]); // the sniff is the only trigger: `editing`/`encoding`/`sheet` are read as they are then

  const body = state ? mappingBody(state) : null;
  const bodyKey = body ? JSON.stringify(body) : "";
  const settledKey = useDebounced(bodyKey, PREVIEW_DEBOUNCE_MS);
  const effectiveHeader = headerRow ?? sniff.data?.header_row ?? null;
  const preview = useQuery({
    queryKey: ["bank-preview", file ? fileKey(file) : "", settledKey, effectiveHeader],
    queryFn: () => {
      const form = new FormData();
      form.append("file", file!);
      form.append("mapping", settledKey);
      if (effectiveHeader !== null) form.append("header_row", String(effectiveHeader));
      return api<BankPreview>("POST", "/bank-formats/preview", form);
    },
    enabled: file !== null && settledKey !== "" && settledKey === bodyKey && effectiveHeader !== null,
    retry: false,
    staleTime: Infinity,
  });

  const columns = file ? (sniff.data ? sniffNames(sniff.data) : []) : (editing?.columns ?? []);
  const values = (column: string): string[] => sniff.data?.columns.find((c) => c.name === column)?.values ?? [];
  const lineChoices = (sniff.data?.lines ?? []).map((l) => l.line);
  const diff = editing && sniff.data ? columnDiff({ names: editing.columns, keys: editing.column_keys }, sniff.data.columns) : null;
  const set = (patch: Partial<MappingState>) => setState((s) => (s ? { ...s, ...patch } : s));
  const missing = state ? missingFields(state) : [];
  const previewCurrent = settledKey === bodyKey && !preview.isFetching;
  // 064: everything that keeps Save off, with the field to fix it; Save is on when nothing does.
  const { blockers, waiting } = saveBlockers({
    name,
    state,
    editing: editing !== null,
    file: file !== null,
    sniff: !file ? "none" : sniff.isError ? "failed" : !sniff.data ? "loading" : effectiveHeader === null || columns.length === 0 ? "no_header" : "ready",
    preview: previewCurrent ? preview.data : undefined,
    previewLoading: !preview.isError && (!previewCurrent || preview.data === undefined),
    previewFailed: preview.isError,
  });
  const saveEnabled = !saving && blockers.length === 0 && waiting === null; // load-state: a computed list, not a query result
  const distinct = (column: string): number => sniff.data?.columns.find((c) => c.name === column)?.distinct ?? 0;

  const save = async () => {
    if (!body) return;
    setSaving(true);
    setSaveError(null);
    try {
      let saved: BankFormat;
      if (file) {
        const form = new FormData();
        form.append("file", file);
        form.append("name", name);
        form.append("mapping", JSON.stringify(body));
        if (effectiveHeader !== null) form.append("header_row", String(effectiveHeader));
        saved = await api<BankFormat>("POST", editing ? `/bank-formats/${editing.id}/remap` : "/bank-formats/", form);
      } else {
        saved = await api<BankFormat>("PATCH", `/bank-formats/${editing!.id}/`, { name, mapping: body });
      }
      await qc.invalidateQueries({ queryKey: bankFormatsKey });
      onSaved(saved);
    } catch (e) {
      // 038: the failure shows next to the button; nothing was saved.
      setSaveError(errorText(e));
    } finally {
      setSaving(false);
    }
  };

  const pickFile = (next: File) => {
    lastSniff.current = null;
    setSheet("");
    setDelimiter("");
    setHeaderRow(null);
    setFile(next);
  };

  return {
    editing,
    name,
    setName,
    file,
    pickFile,
    sheet,
    setSheet,
    encoding,
    setEncoding,
    delimiter,
    setDelimiter,
    headerRow,
    setHeaderRow,
    state,
    setState,
    set,
    sniff,
    preview,
    previewCurrent,
    body,
    effectiveHeader,
    columns,
    values,
    lineChoices,
    diff,
    missing,
    blockers,
    waiting,
    distinct,
    saving,
    saveError,
    saveEnabled,
    save,
  };
}
