// Ticket 042: map an unknown bank's CSV once. Name → columns → preview → save (+ upload).
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useRef, useState } from "react";

import { api, ApiError, type BankFormat, type BankPreview, type BankSniff, type BankUploadResult, type GroupDetail } from "../api";
import Sheet from "../components/Sheet";
import { Button, INPUT, LoadFailure, LoadingBlock } from "../components/ui";
import {
  canSave,
  cellErrorText,
  DATE_FORMATS,
  DELIMITERS,
  ENCODINGS,
  fileKey,
  mappingBody,
  mappingFromFormat,
  mappingFromSniff,
  missingFields,
  previewCountsLine,
  THOUSANDS,
  type MappingState,
} from "../lib/bankFormats";
import { formatMoney } from "../lib/money";

export type WizardMode = { kind: "create" } | { kind: "edit"; format: BankFormat };

interface Props {
  group: GroupDetail;
  file: File;
  mode: WizardMode;
  /** Upload the file after saving (the import flow); Settings edits only save. */
  stage: boolean;
  fromDate?: string;
  onDone: (result: BankUploadResult | null) => void;
  onClose: () => void;
}

const SELECT = "min-h-11 w-full rounded-md border border-line bg-card px-2";

const errorText = (e: unknown) => (e instanceof ApiError ? e.detail || e.code : "Something went wrong");

function ColumnSelect({ label, value, columns, optional, onChange, testId }: { label: string; value: string; columns: string[]; optional?: boolean; onChange: (v: string) => void; testId?: string }) {
  return (
    <label className="block space-y-1">
      <span className="text-sm text-muted">{label}</span>
      <select aria-label={label} data-testid={testId} className={SELECT} value={value} onChange={(e) => onChange(e.target.value)}>
        <option value="">{optional ? "Not in this file" : "Choose a column"}</option>
        {columns.map((c) => (
          <option key={c} value={c}>
            {c}
          </option>
        ))}
      </select>
    </label>
  );
}

function PreviewTable({ preview }: { preview: BankPreview }) {
  return (
    <ul className="space-y-2" data-testid="preview-rows">
      {preview.rows.map((r) => (
        <li key={r.line} data-testid="preview-row" data-kind={r.kind} className={`rounded-md border p-2 text-sm ${r.kind === "error" ? "border-danger" : "border-line"} bg-card`}>
          <div className="flex items-start justify-between gap-2">
            <span className="min-w-0 break-words">
              <span className="text-muted">Line {r.line} · </span>
              {r.kind === "out" ? r.description : r.kind === "in" ? "Money in — skipped" : r.kind === "ignored" ? "No date or amount — skipped" : "Cannot read"}
            </span>
            {r.kind === "out" && r.amount_cents !== null && (
              <span className="shrink-0">
                {formatMoney(r.amount_cents)} {r.currency}
              </span>
            )}
          </div>
          {r.kind === "out" && <div className="text-xs text-muted">{r.date}</div>}
          {r.errors.map((e, i) => (
            <p key={i} data-testid="cell-error" className="break-words text-danger">
              {e.column} “{e.value}”: {cellErrorText(e.code)}
            </p>
          ))}
        </li>
      ))}
    </ul>
  );
}

export default function BankFormatWizard({ group, file, mode, stage, fromDate, onDone, onClose }: Props) {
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

  return (
    <Sheet title={title} onClose={onClose}>
      <div className="space-y-4" data-testid="bank-format-wizard">
        <ol className="flex gap-2 text-xs text-muted" aria-label="Steps">
          {["Name", "Columns", "Preview"].map((label, i) => (
            <li key={label} aria-current={step === i + 1 ? "step" : undefined} className={step === i + 1 ? "font-semibold text-ink" : ""}>
              {i + 1}. {label}
            </li>
          ))}
        </ol>
        {sniff.isPending && <LoadingBlock label="the file" />}
        {sniff.isError && <LoadFailure label="the file" error={sniff.error} retrying={sniff.isFetching} onRetry={() => void sniff.refetch()} />}

        {step === 1 && sniff.isSuccess && (
          <div className="space-y-3">
            <p>We don’t know this bank yet. Name it once; next time a file with the same columns is read automatically.</p>
            <label className="block space-y-1">
              <span className="text-sm text-muted">Bank name</span>
              <input data-testid="format-name" className={INPUT} maxLength={60} placeholder="e.g. Intesa Sanpaolo" value={name} onChange={(e) => setName(e.target.value)} />
            </label>
            <p className="text-sm text-muted">
              Found {columns.length} columns{sniff.data.header_row ? ` on line ${sniff.data.header_row}` : ""}.
            </p>
            <Button variant="primary" className="w-full" disabled={!name.trim()} onClick={() => setStep(2)}>
              Next
            </Button>
          </div>
        )}

        {step === 2 && sniff.isSuccess && state && (
          <div className="space-y-3">
            {mode.kind === "edit" && (
              <label className="block space-y-1">
                <span className="text-sm text-muted">Bank name</span>
                <input data-testid="format-name" className={INPUT} maxLength={60} value={name} onChange={(e) => setName(e.target.value)} />
              </label>
            )}
            {sniff.data.header_row === null && headerRow === null && <p className="text-sm text-danger">Choose the line that holds the column names.</p>}
            <ColumnSelect label="Date" testId="map-date" value={state.dateColumn} columns={columns} onChange={(v) => set({ dateColumn: v })} />
            <label className="block space-y-1">
              <span className="text-sm text-muted">Date format</span>
              <select aria-label="Date format" className={SELECT} value={state.dateFormat} onChange={(e) => set({ dateFormat: e.target.value })}>
                <option value="">Choose a format</option>
                {DATE_FORMATS.map((f) => (
                  <option key={f} value={f}>
                    {f}
                  </option>
                ))}
              </select>
            </label>
            <label className="block space-y-1">
              <span className="text-sm text-muted">Amounts</span>
              <select aria-label="Amounts" className={SELECT} value={state.amountMode} onChange={(e) => set({ amountMode: e.target.value as MappingState["amountMode"] })}>
                <option value="signed">One column with + and −</option>
                <option value="debit_credit">Money out and money in columns</option>
              </select>
            </label>
            {state.amountMode === "signed" ? (
              <>
                <ColumnSelect label="Amount" value={state.amountColumn} columns={columns} onChange={(v) => set({ amountColumn: v })} />
                <label className="block space-y-1">
                  <span className="text-sm text-muted">Money out is</span>
                  <select aria-label="Money out is" className={SELECT} value={state.moneyOut} onChange={(e) => set({ moneyOut: e.target.value as MappingState["moneyOut"] })}>
                    <option value="negative">Negative (−12,50)</option>
                    <option value="positive">Positive (12,50)</option>
                  </select>
                </label>
              </>
            ) : (
              <>
                <ColumnSelect label="Money out" testId="map-debit" value={state.debitColumn} columns={columns} onChange={(v) => set({ debitColumn: v })} />
                <ColumnSelect label="Money in" value={state.creditColumn} columns={columns} onChange={(v) => set({ creditColumn: v })} />
              </>
            )}
            <div className="grid grid-cols-2 gap-2">
              <label className="block space-y-1">
                <span className="text-sm text-muted">Decimal</span>
                <select aria-label="Decimal separator" data-testid="map-decimal" className={SELECT} value={state.decimal} onChange={(e) => set({ decimal: e.target.value })}>
                  <option value="">Choose</option>
                  <option value=",">Comma 12,50</option>
                  <option value=".">Dot 12.50</option>
                </select>
              </label>
              <label className="block space-y-1">
                <span className="text-sm text-muted">Thousands</span>
                <select aria-label="Thousands separator" data-testid="map-thousands" className={SELECT} value={state.thousands} onChange={(e) => set({ thousands: e.target.value })}>
                  {THOUSANDS.map((t) => (
                    <option key={t.label} value={t.value}>
                      {t.label}
                    </option>
                  ))}
                </select>
              </label>
            </div>
            {[0, 1, 2].map((i) => (
              <ColumnSelect
                key={i}
                label={i === 0 ? "Description" : `Description, part ${i + 1}`}
                optional={i > 0}
                value={state.descriptions[i]}
                columns={columns}
                onChange={(v) => {
                  const next = [...state.descriptions] as MappingState["descriptions"];
                  next[i] = v;
                  set({ descriptions: next });
                }}
              />
            ))}
            <ColumnSelect label="Shop / merchant" optional value={state.merchant} columns={columns} onChange={(v) => set({ merchant: v })} />
            <ColumnSelect label="Bank reference" optional value={state.reference} columns={columns} onChange={(v) => set({ reference: v })} />
            <ColumnSelect label={`Currency (else ${group.currency})`} optional value={state.currency} columns={columns} onChange={(v) => set({ currency: v })} />
            <details className="rounded-md bg-sunken p-3">
              <summary className="min-h-11 content-center text-sm">File settings</summary>
              <div className="mt-2 space-y-2">
                <label className="block space-y-1">
                  <span className="text-sm text-muted">Column names are on line</span>
                  <select aria-label="Header line" className={SELECT} value={effectiveHeader ?? ""} onChange={(e) => setHeaderRow(e.target.value ? Number(e.target.value) : null)}>
                    <option value="">Choose a line</option>
                    {lineChoices.map((n) => (
                      <option key={n} value={n}>
                        {n}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="block space-y-1">
                  <span className="text-sm text-muted">Separator</span>
                  <select aria-label="Separator" className={SELECT} value={delimiter || sniff.data.delimiter} onChange={(e) => setDelimiter(e.target.value)}>
                    {DELIMITERS.map((d) => (
                      <option key={d.label} value={d.value}>
                        {d.label}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="block space-y-1">
                  <span className="text-sm text-muted">Text encoding</span>
                  <select aria-label="Text encoding" className={SELECT} value={encoding} onChange={(e) => setEncoding(e.target.value)}>
                    {ENCODINGS.map((d) => (
                      <option key={d.label} value={d.value}>
                        {d.label}
                      </option>
                    ))}
                  </select>
                </label>
              </div>
            </details>
            {missing.length > 0 && <p className="text-sm text-muted">Still needed: {missing.join(", ")}.</p>}
            <div className="flex gap-2">
              {mode.kind === "create" && (
                <Button className="flex-1" onClick={() => setStep(1)}>
                  Back
                </Button>
              )}
              <Button variant="primary" data-testid="to-preview" className="flex-1" disabled={body === null} onClick={() => setStep(3)}>
                Preview
              </Button>
            </div>
          </div>
        )}

        {step === 3 && (
          <div className="space-y-3">
            {preview.isFetching && <LoadingBlock label="the preview" />}
            {preview.isError && <LoadFailure label="the preview" error={preview.error} retrying={preview.isFetching} onRetry={() => void preview.refetch()} />}
            {preview.data && !preview.isFetching && (
              <>
                <p data-testid="preview-summary" className="text-sm">
                  {previewCountsLine(preview.data, formatMoney)}
                </p>
                {preview.data.file_errors.map((f) => (
                  <p key={f.code} role="alert" className="break-words text-sm text-danger">
                    {f.message}
                  </p>
                ))}
                {!preview.data.clean && <p className="text-sm text-danger">Fix the columns or separators until every line reads. Save stays off until then.</p>}
                <PreviewTable preview={preview.data} />
              </>
            )}
            <div className="flex gap-2">
              <Button className="flex-1" disabled={saving} onClick={() => setStep(2)}>
                Back
              </Button>
              <Button variant="primary" data-testid="save-format" className="flex-1" disabled={!saveEnabled} onClick={() => void save()}>
                {saved ? "Upload again" : stage ? "Save and import" : "Save"}
              </Button>
            </div>
            {saveError && (
              <p role="alert" data-testid="save-error" className="break-words text-sm text-danger">
                {saveError}
              </p>
            )}
          </div>
        )}
      </div>
    </Sheet>
  );
}
