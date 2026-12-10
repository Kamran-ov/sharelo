// Ticket 053: the format wizard's state and requests, shared by the phone sheet
// (`BankFormatWizard.tsx`, DOM unchanged) and the desktop view (`DesktopBankFormatWizard.tsx`).
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useRef, useState } from "react";

import { api, ApiError, type BankFormat, type BankPreview, type BankSniff, type BankUploadResult, type GroupDetail } from "../api";
import { canSave, fileKey, mappingBody, mappingFromFormat, mappingFromSniff, missingFields, type MappingState } from "../lib/bankFormats";

export type WizardMode = { kind: "create" } | { kind: "edit"; format: BankFormat };

export interface WizardProps {
  group: GroupDetail;
  file: File;
  mode: WizardMode;
  /** Upload the file after saving (the import flow); Settings edits only save. */
  stage: boolean;
  fromDate?: string;
  onDone: (result: BankUploadResult | null) => void;
  onClose: () => void;
}

const errorText = (e: unknown) => (e instanceof ApiError ? e.detail || e.code : "Something went wrong");

export function useBankFormatWizard({ group, file, mode, stage, fromDate, onDone }: WizardProps) {
  const qc = useQueryClient();
  const [step, setStep] = useState<1 | 2 | 3>(mode.kind === "edit" ? 2 : 1);
  const [name, setName] = useState(mode.kind === "edit" ? mode.format.name : "");
  // File settings: changing one asks the server to sniff again.
  const [encoding, setEncoding] = useState(mode.kind === "edit" ? (mode.format.mapping.encoding ?? "") : "");
  const [delimiter, setDelimiter] = useState("");
  const [headerRow, setHeaderRow] = useState<number | null>(null);
  const [state, setState] = useState<MappingState | null>(null);
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);

  const sniff = useQuery({
    queryKey: ["bank-sniff", group.id, fileKey(file), encoding, delimiter, headerRow],
    queryFn: () => {
      const form = new FormData();
      form.append("file", file);
      if (encoding) form.append("encoding", encoding);
      if (delimiter) form.append("delimiter", delimiter);
      if (headerRow !== null) form.append("header_row", String(headerRow));
      return api<BankSniff>("POST", `/groups/${group.id}/bank-formats/sniff`, form);
    },
    retry: false,
    staleTime: Infinity,
  });

  // Each new sniff (first open, or a changed file setting) restarts the mapping from its guesses;
  // edit mode starts from the stored mapping once. Re-renders never reset what the user picked.
  const modeRef = useRef(mode);
  const encodingRef = useRef(encoding);
  encodingRef.current = encoding;
  useEffect(() => {
    const data = sniff.data;
    if (!data) return;
    setState((prev) => {
      const m = modeRef.current;
      const fresh = m.kind === "edit" && prev === null ? mappingFromFormat(m.format, data) : mappingFromSniff(data);
      return { ...fresh, encoding: encodingRef.current };
    });
  }, [sniff.data]);

  const body = state ? mappingBody(state) : null;
  const bodyKey = body ? JSON.stringify(body) : "";
  const effectiveHeader = headerRow ?? sniff.data?.header_row ?? null;
  const preview = useQuery({
    queryKey: ["bank-preview", group.id, fileKey(file), bodyKey, effectiveHeader],
    queryFn: () => {
      const form = new FormData();
      form.append("file", file);
      form.append("mapping", bodyKey);
      if (effectiveHeader !== null) form.append("header_row", String(effectiveHeader));
      return api<BankPreview>("POST", `/groups/${group.id}/bank-formats/preview`, form);
    },
    enabled: body !== null && effectiveHeader !== null,
    retry: false,
    staleTime: Infinity,
  });

  const columns = sniff.data?.columns ?? [];
  const lineChoices = useMemo(() => (sniff.data?.lines ?? []).map((l) => l.line), [sniff.data]);
  const set = (patch: Partial<MappingState>) => setState((s) => (s ? { ...s, ...patch } : s));
  const saveEnabled = canSave(name, preview.data, preview.isFetching) && !saving;

  const upload = async () => {
    const form = new FormData();
    form.append("file", file);
    if (fromDate) form.append("from_date", fromDate);
    const result = await api<BankUploadResult>("POST", `/groups/${group.id}/bank-imports/`, form);
    onDone(result);
  };

  const save = async () => {
    if (!body) return;
    setSaving(true);
    setSaveError(null);
    try {
      if (!saved) {
        const form = new FormData();
        form.append("file", file);
        form.append("name", name);
        form.append("mapping", JSON.stringify(body));
        if (effectiveHeader !== null) form.append("header_row", String(effectiveHeader));
        const path = mode.kind === "edit" ? `/groups/${group.id}/bank-formats/${mode.format.id}/remap` : `/groups/${group.id}/bank-formats/`;
        await api<BankFormat>("POST", path, form);
        setSaved(true);
        await qc.invalidateQueries({ queryKey: ["bank-formats", group.id] });
      }
      if (stage) await upload();
      else onDone(null);
    } catch (e) {
      // 038: the failure shows next to the button. A saved format stays saved, so the retry
      // only uploads again (the file is now recognised).
      setSaveError(errorText(e));
    } finally {
      setSaving(false);
    }
  };

  const title = mode.kind === "edit" ? `Edit ${mode.format.name}` : "New bank format";
  const missing = state ? missingFields(state) : [];


  return {
    step,
    setStep,
    name,
    setName,
    encoding,
    setEncoding,
    delimiter,
    setDelimiter,
    headerRow,
    setHeaderRow,
    state,
    setState,
    set,
    saving,
    saved,
    saveError,
    sniff,
    preview,
    body,
    effectiveHeader,
    columns,
    lineChoices,
    saveEnabled,
    save,
    title,
    missing,
  };
}
