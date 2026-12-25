// Ticket 060: create or edit one of MY bank formats from a sample file (CSV or XLSX).
// Name → sample → amount mode → one role per column → direction/status values → live preview →
// Save. Nothing is imported here. Phone: one card per column; desktop: the sample as a table with
// a role dropdown above each column (053 rule) and a sticky first column.
import { useRef } from "react";

import type { BankPreview } from "../api";
import FilePicker from "../components/FilePicker";
import { Button, Chip, INPUT, LoadFailure, LoadingBlock } from "../components/ui";
import {
  addSkipRule,
  AMOUNT_MODES,
  cellErrorText,
  chipValues,
  DATE_FORMATS,
  DELIMITERS,
  ENCODINGS,
  MAX_SKIP_VALUES,
  previewCountsLine,
  removeSkipRule,
  roleOf,
  roleOptions,
  SHOP_ROLES_HELP,
  setDirection,
  setSkipColumn,
  skipReasonText,
  THOUSANDS,
  toggleKeep,
  toggleSkipValue,
  withAmountMode,
  withRole,
  type ColumnRole,
  type DirectionChoice,
  type MappingState,
} from "../lib/bankFormats";
import { formatMoney } from "../lib/money";
import { useBankFormatEditor, type EditorProps } from "./useBankFormatEditor";

export type { EditorMode } from "./useBankFormatEditor";

const SELECT = "min-h-11 w-full min-w-0 rounded-md border border-line bg-card px-2 text-sm text-ink";
const LABEL = "flex min-w-0 flex-col gap-1 text-sm text-muted";

function RoleSelect({ state, column, columns, onPick }: { state: MappingState; column: string; columns: string[]; onPick: (role: ColumnRole) => void }) {
  const role = roleOf(state, column);
  return (
    <select aria-label={`Role of ${column}`} data-testid="column-role" className={SELECT} value={role} onChange={(e) => onPick(e.target.value as ColumnRole)}>
      {roleOptions(state, column, columns).map((r) => (
        <option key={r.role} value={r.role}>
          {r.label}
        </option>
      ))}
    </select>
  );
}

const CHOICES: { choice: Exclude<DirectionChoice, "">; label: string }[] = [
  { choice: "out", label: "Money out" },
  { choice: "in", label: "Money in" },
  { choice: "skip", label: "Skip" },
];

function DirectionValues({ state, values, onChange }: { state: MappingState; values: string[]; onChange: (next: MappingState) => void }) {
  const all = chipValues(values, Object.keys(state.directions));
  return (
    <fieldset className="space-y-2 rounded-md bg-sunken p-3" data-testid="direction-values" data-field="directions">
      <legend className="text-sm font-medium">What each “{state.directionColumn}” value means</legend>
      {all.length === 0 && <p className="text-sm text-muted">Upload a sample to see this column’s values.</p>}
      {all.map((v) => (
        <div key={v} className="flex flex-wrap items-center gap-2" role="group" aria-label={`Direction ${v}`}>
          <span className="min-w-24 font-mono text-sm">{v}</span>
          {CHOICES.map((c) => (
            <Chip key={c.choice} data-testid={`direction-${v}-${c.choice}`} selected={state.directions[v] === c.choice} onClick={() => onChange(setDirection(state, v, c.choice))}>
              {c.label}
            </Chip>
          ))}
        </div>
      ))}
      <p className="text-xs text-muted">A value with no choice makes its lines errors in the preview, never money out by accident.</p>
    </fieldset>
  );
}

function StatusValues({ state, values, onChange }: { state: MappingState; values: string[]; onChange: (next: MappingState) => void }) {
  const all = chipValues(values, state.statusKeep);
  return (
    <fieldset className="space-y-2 rounded-md bg-sunken p-3" data-testid="status-values" data-field="statuses">
      <legend className="text-sm font-medium">Keep only rows whose “{state.statusColumn}” is</legend>
      <div className="flex flex-wrap gap-2">
        {all.map((v) => (
          <Chip key={v} data-testid={`status-${v}`} selected={state.statusKeep.includes(v)} onClick={() => onChange(toggleKeep(state, v))}>
            {v}
          </Chip>
        ))}
      </div>
      <p className="text-xs text-muted">Other rows are skipped and counted with their status in the import summary.</p>
    </fieldset>
  );
}

/** 064: skip the rows whose column holds a ticked value. The column may hold a role as well. */
function SkipRules({ state, columns, values, distinct, sample, onChange }: { state: MappingState; columns: string[]; values: (c: string) => string[]; distinct: (c: string) => number; sample: boolean; onChange: (next: MappingState) => void }) {
  const used = state.skipRules.map((r) => r.column);
  return (
    <fieldset className="space-y-3 rounded-md bg-sunken p-3" data-testid="skip-rules">
      <legend className="text-sm font-medium">Skip rows by a column’s value</legend>
      <p className="text-xs text-muted">For example currency exchanges. Skipped rows are counted in the import summary. A value this sample does not have is kept and marked “New value” in review.</p>
      {state.skipRules.map((rule, i) => (
        <div key={i} className="space-y-2" data-field={`skip-${i}`} data-testid="skip-rule">
          <div className="flex items-end gap-2">
            <label className={`${LABEL} flex-1`}>
              Column
              <select aria-label={`Skip column ${i + 1}`} className={SELECT} value={rule.column} disabled={!sample} onChange={(ev) => onChange(setSkipColumn(state, i, ev.target.value))}>
                <option value="">Choose a column</option>
                {columns
                  .filter((c) => c === rule.column || !used.includes(c))
                  .map((c) => (
                    <option key={c} value={c} disabled={c !== rule.column && (distinct(c) === 0 || distinct(c) > MAX_SKIP_VALUES)}>
                      {c}
                      {distinct(c) > MAX_SKIP_VALUES ? " (too many different values)" : ""}
                    </option>
                  ))}
              </select>
            </label>
            <Button aria-label={`Remove skip rule ${i + 1}`} onClick={() => onChange(removeSkipRule(state, i))}>
              Remove
            </Button>
          </div>
          {rule.column && (
            <div className="flex flex-wrap gap-2" role="group" aria-label={`Skip when ${rule.column} is`}>
              {chipValues(sample ? values(rule.column) : rule.known, rule.values).map((v) => (
                <Chip key={v} data-testid={`skip-${v}`} selected={rule.values.includes(v)} onClick={() => onChange(toggleSkipValue(state, i, v))}>
                  {v}
                </Chip>
              ))}
            </div>
          )}
        </div>
      ))}
      {sample ? (
        <Button data-testid="add-skip-rule" disabled={state.skipRules.length >= 10} onClick={() => onChange(addSkipRule(state))}>
          Add a rule
        </Button>
      ) : (
        <p className="text-xs text-muted">Upload a sample file to add a rule.</p>
      )}
    </fieldset>
  );
}

type PreviewRow = BankPreview["rows"][number];

function kindText(r: PreviewRow): string {
  if (r.kind === "out") return "Money out";
  if (r.kind === "in") return "Money in";
  if (r.kind === "skipped") return `Skip: ${skipReasonText(r.skip_reason)}`;
  // 061: a repeat of an earlier line with the same bank row id; skipped, never blocks Save.
  if (r.kind === "identical") return r.same_as ? `Skipped: same as line ${r.same_as}` : "Skipped: identical line";
  return "Cannot read";
}

/** " · part 1/2" on a line that is one balance's part of a payment (061). */
const partText = (r: PreviewRow) => (r.payment_part && r.payment_parts ? ` · part ${r.payment_part}/${r.payment_parts}` : "");

function PreviewCards({ rows, currency }: { rows: PreviewRow[]; currency: string }) {
  return (
    <ul className="space-y-2" data-testid="preview-rows">
      {rows.map((r) => (
        <li key={r.line} data-testid="preview-row" data-kind={r.kind} className={`rounded-md border p-2 text-sm ${r.kind === "error" ? "border-danger" : "border-line"} bg-card`}>
          <div className="flex items-start justify-between gap-2">
            <span className="min-w-0 break-words">
              <span className="text-muted">Line {r.line} · </span>
              {r.kind === "out" || r.kind === "in" ? r.merchant || r.description : kindText(r)}
            </span>
            {r.amount_cents !== null && (
              <span className="shrink-0">
                {formatMoney(r.amount_cents)} {r.currency ?? currency}
              </span>
            )}
          </div>
          {(r.kind === "out" || r.kind === "in") && (
            <div className="text-xs text-muted">
              {r.date} · {kindText(r)}
              {partText(r)}
              {r.hints.map((h) => ` · ${h.column}: ${h.value}`).join("")}
            </div>
          )}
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

function PreviewTable({ rows, currency }: { rows: PreviewRow[]; currency: string }) {
  return (
    <div className="overflow-auto rounded-card border border-line bg-card">
      <table aria-label="Preview" className="w-full border-collapse text-sm" data-testid="preview-rows">
        <thead>
          <tr className="border-b border-line text-left text-muted">
            {["Line", "Date", "Amount", "Currency", "Shop", "In / out", "Hints", "Description"].map((h) => (
              <th key={h} scope="col" className="h-(--table-row-height) px-2 font-semibold">
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.line} data-testid="preview-row" data-kind={r.kind} className="border-b border-line-subtle align-top last:border-b-0">
              <td className="px-2 py-1 tabular-nums text-muted">{r.line}</td>
              <td className="whitespace-nowrap px-2 py-1 tabular-nums">{r.date ?? ""}</td>
              <td className="px-2 py-1 text-right tabular-nums">{r.amount_cents === null ? "" : formatMoney(r.amount_cents)}</td>
              <td className="px-2 py-1">{r.amount_cents === null ? "" : (r.currency ?? currency)}</td>
              <td className="max-w-48 break-words px-2 py-1">{r.merchant ?? ""}</td>
              <td className={`whitespace-nowrap px-2 py-1 ${r.kind === "error" ? "text-danger" : r.kind === "out" ? "" : "text-muted"}`}>
                {kindText(r)}
                {partText(r)}
              </td>
              <td className="max-w-48 break-words px-2 py-1 text-xs text-muted">{r.hints.map((h) => `${h.column}: ${h.value}`).join(" · ")}</td>
              <td className="break-words px-2 py-1">
                {r.description}
                {r.errors.map((e, i) => (
                  <span key={i} role="alert" data-testid="cell-error" className="block text-xs text-danger">
                    {e.column} “{e.value}”: {cellErrorText(e.code)}
                  </span>
                ))}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function BankFormatEditor({ desktop = false, ...props }: EditorProps & { desktop?: boolean }) {
  const e = useBankFormatEditor(props);
  const { editing, name, setName, file, pickFile, sheet, setSheet, encoding, setEncoding, delimiter, setDelimiter, setHeaderRow, state, setState, set, sniff, preview, previewCurrent, effectiveHeader, columns, values, lineChoices, diff, missing, blockers, waiting, distinct, saving, saveError, saveEnabled, save } = e;
  const root = useRef<HTMLElement>(null);
  /** 064: from the list next to Save to the field that keeps it off. */
  const jumpTo = (field: string) => {
    const at = root.current?.querySelector<HTMLElement>(`[data-field="${field}"]`);
    if (!at) return;
    const folded = at.closest("details");
    if (folded) folded.open = true;
    // For a missing column role: the first column still on Ignore.
    const roles = [...at.querySelectorAll<HTMLSelectElement>('[data-testid="column-role"]')];
    const target = roles.find((s) => s.value === "ignore") ?? at.querySelector<HTMLElement>("input, select, button") ?? at;
    const focus = field === "preview" ? at : target;
    focus.scrollIntoView?.({ block: "center" });
    focus.focus({ preventScroll: true });
  };
  const pick = (column: string, role: ColumnRole) => setState((s) => (s ? withRole(s, column, role) : s));
  const groupCurrency = "the group’s currency";
  const sampleLines = (sniff.data?.lines ?? []).filter((l) => effectiveHeader === null || l.line > effectiveHeader).slice(0, 10);
  const title = editing ? `Edit ${editing.name}` : "New bank format";

  return (
    <section ref={root} aria-label={title} data-testid="bank-format-editor" className="space-y-4">
      <label className={LABEL} data-field="name">
        Name
        <input data-testid="format-name" className={INPUT} maxLength={60} placeholder="e.g. Wise EUR" value={name} onChange={(ev) => setName(ev.target.value)} />
      </label>

      <div className="space-y-2" data-field="sample">
        <p className="text-sm text-muted">
          {editing
            ? "Change any setting below, or upload a new sample if the bank changed its export."
            : "Upload a sample export from this bank (CSV or XLSX). Nothing is imported here."}
        </p>
        <FilePicker label={editing ? "New sample file (optional)" : "Sample file"} file={file} onFile={pickFile} disabled={saving} />
        {sniff.data && sniff.data.sheets.length > 1 && (
          <label className={LABEL}>
            Sheet
            <select aria-label="Sheet" className={SELECT} value={sheet || sniff.data.sheet || ""} onChange={(ev) => setSheet(ev.target.value)}>
              {sniff.data.sheets.map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </select>
          </label>
        )}
      </div>

      {file && sniff.isPending && <LoadingBlock label="the file" />}
      {file && sniff.isError && <LoadFailure label="the file" error={sniff.error} retrying={sniff.isFetching} onRetry={() => void sniff.refetch()} />}

      {diff && (diff.missing.length > 0 || diff.added.length > 0) && (
        <div role="status" data-testid="column-diff" className="space-y-1 rounded-md bg-highlight-soft p-3 text-sm">
          {diff.added.length > 0 && <p data-testid="diff-added">New columns in this file: {diff.added.join(", ")}</p>}
          {diff.missing.length > 0 && <p data-testid="diff-missing">Missing compared to the saved format: {diff.missing.join(", ")}</p>}
        </div>
      )}

      {file && sniff.data && (
        <details className="rounded-md bg-sunken p-3" open={effectiveHeader === null || undefined}>
          <summary className="min-h-11 content-center text-sm">File settings</summary>
          <div className={`mt-2 grid gap-2 ${desktop ? "grid-cols-3" : "grid-cols-1"}`}>
            <label className={LABEL} data-field="header">
              Column names are on line
              <select aria-label="Header line" className={SELECT} value={effectiveHeader ?? ""} onChange={(ev) => setHeaderRow(ev.target.value ? Number(ev.target.value) : null)}>
                <option value="">Choose a line</option>
                {lineChoices.map((n) => (
                  <option key={n} value={n}>
                    {n}
                  </option>
                ))}
              </select>
            </label>
            {sniff.data.file_type === "csv" && (
              <>
                <label className={LABEL} data-field="separator">
                  Separator
                  <select aria-label="Separator" className={SELECT} value={delimiter || sniff.data.delimiter || ""} onChange={(ev) => setDelimiter(ev.target.value)}>
                    {DELIMITERS.map((d) => (
                      <option key={d.label} value={d.value}>
                        {d.label}
                      </option>
                    ))}
                  </select>
                </label>
                <label className={LABEL}>
                  Text encoding
                  <select aria-label="Text encoding" className={SELECT} value={encoding} onChange={(ev) => setEncoding(ev.target.value)}>
                    {ENCODINGS.map((d) => (
                      <option key={d.label} value={d.value}>
                        {d.label}
                      </option>
                    ))}
                  </select>
                </label>
              </>
            )}
          </div>
        </details>
      )}

      {state && (columns.length > 0 || !file) && (
        <>
          <fieldset className="space-y-2">
            <legend className="text-sm font-medium">Amounts</legend>
            <div className={`grid gap-2 ${desktop ? "grid-cols-3" : "grid-cols-1"}`}>
              {AMOUNT_MODES.map((m) => (
                <label key={m.mode} className={`flex min-h-11 cursor-pointer items-start gap-2 rounded-md border p-3 ${state.amountMode === m.mode ? "border-highlight bg-highlight-soft" : "border-line bg-card"}`}>
                  <input type="radio" name="amount-mode" className="mt-1 size-4" data-testid={`amount-mode-${m.mode}`} checked={state.amountMode === m.mode} onChange={() => setState((s) => (s ? withAmountMode(s, m.mode) : s))} />
                  <span>
                    <span className="block font-medium">{m.label}</span>
                    <span className="block text-xs text-muted">{m.hint}</span>
                  </span>
                </label>
              ))}
            </div>
          </fieldset>

          <div className="space-y-2" data-field="columns">
            <p className="text-sm font-medium">What each column holds</p>
            {desktop ? (
              <div className="max-h-[50vh] overflow-auto rounded-card border border-line bg-card">
                <table aria-label="Sample" className="w-full border-collapse text-sm">
                  <thead className="sticky top-0 z-10 bg-card">
                    <tr>
                      <td className="sticky left-0 z-20 w-12 bg-card px-2 pt-2" />
                      {columns.map((c) => (
                        <td key={c} className="min-w-36 px-2 pt-2 align-bottom">
                          <RoleSelect state={state} column={c} columns={columns} onPick={(r) => pick(c, r)} />
                        </td>
                      ))}
                    </tr>
                    <tr className="border-b border-line">
                      <th scope="col" className="sticky left-0 z-20 h-(--table-row-height) bg-card px-2 text-right font-semibold text-muted">
                        Line
                      </th>
                      {columns.map((c) => (
                        <th key={c} scope="col" className={`h-(--table-row-height) px-2 text-left font-semibold ${roleOf(state, c) === "ignore" ? "text-muted" : "text-ink"}`}>
                          {c}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {sampleLines.map((l) => (
                      <tr key={l.line} className="h-(--table-row-height-compact) border-b border-line-subtle last:border-b-0">
                        <td className="sticky left-0 bg-card px-2 text-right tabular-nums text-muted">{l.line}</td>
                        {columns.map((c, i) => (
                          <td key={c} className={`max-w-64 truncate px-2 ${roleOf(state, c) === "ignore" ? "text-muted" : ""}`}>
                            {l.cells[i] ?? ""}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <ul className="space-y-2" data-testid="column-cards">
                {columns.map((c) => (
                  <li key={c} className="space-y-2 rounded-card border border-line bg-card p-3">
                    <div className="break-words font-medium">{c}</div>
                    {values(c).length > 0 && <div className="break-words text-xs text-muted">e.g. {values(c).slice(0, 3).join(" · ")}</div>}
                    <RoleSelect state={state} column={c} columns={columns} onPick={(r) => pick(c, r)} />
                  </li>
                ))}
              </ul>
            )}
          </div>

          {state.amountMode === "signed" && (
            <label className={LABEL}>
              Money out is
              <select aria-label="Money out is" className={SELECT} value={state.moneyOut} onChange={(ev) => set({ moneyOut: ev.target.value as MappingState["moneyOut"] })}>
                <option value="negative">Negative (−12.50)</option>
                <option value="positive">Positive (12.50)</option>
              </select>
            </label>
          )}
          {state.amountMode === "direction" && state.directionColumn && <DirectionValues state={state} values={values(state.directionColumn)} onChange={setState} />}
          {state.statusColumn && <StatusValues state={state} values={values(state.statusColumn)} onChange={setState} />}
          <SkipRules state={state} columns={columns} values={values} distinct={distinct} sample={!!file} onChange={setState} />

          <label className="flex min-h-11 items-center gap-3 text-sm">
            <input type="checkbox" className="size-5" data-testid="money-in" checked={state.moneyIn} onChange={(ev) => set({ moneyIn: ev.target.checked })} />
            <span>Import money in (refunds, income) for a decision in review</span>
          </label>
          {state.reference && (
            <label className="flex min-h-11 items-center gap-3 text-sm">
              <input type="checkbox" className="size-5" data-testid="merge-parts" checked={state.mergeParts} onChange={(ev) => set({ mergeParts: ev.target.checked })} />
              <span>Merge lines with the same id into one payment</span>
            </label>
          )}
          <p data-testid="shop-roles-help" className="text-xs text-muted">
            {SHOP_ROLES_HELP}
          </p>

          <div className={`grid gap-3 ${desktop ? "grid-cols-4" : "grid-cols-2"}`}>
            <label className={LABEL} data-field="date-format">
              Date format
              <select aria-label="Date format" data-testid="date-format" className={SELECT} value={state.dateFormat} onChange={(ev) => set({ dateFormat: ev.target.value })}>
                <option value="">Choose a format</option>
                {DATE_FORMATS.map((f) => (
                  <option key={f} value={f}>
                    {f}
                  </option>
                ))}
              </select>
            </label>
            <label className={LABEL} data-field="decimal">
              Decimal
              <select aria-label="Decimal separator" className={SELECT} value={state.decimal} onChange={(ev) => set({ decimal: ev.target.value })}>
                <option value="">Choose</option>
                <option value=",">Comma 12,50</option>
                <option value=".">Dot 12.50</option>
              </select>
            </label>
            <label className={LABEL}>
              Thousands
              <select aria-label="Thousands separator" className={SELECT} value={state.thousands} onChange={(ev) => set({ thousands: ev.target.value })}>
                {THOUSANDS.map((t) => (
                  <option key={t.label} value={t.value}>
                    {t.label}
                  </option>
                ))}
              </select>
            </label>
          </div>
          <p className="text-sm text-muted">{state.currency ? `Currency from “${state.currency}”.` : "No Currency column: every row takes the group’s currency at import."}</p>


          <div className="space-y-2 outline-none" data-field="preview" tabIndex={-1}>
            <h3 className="font-heading text-md font-semibold">Preview</h3>
            {!file && <p className="text-sm text-muted">Upload a sample file to see how its rows are read.</p>}
            {file && missing.length === 0 && (!previewCurrent || preview.isPending) && !preview.isError && <LoadingBlock label="the preview" />}
            {preview.isError && <LoadFailure label="the preview" error={preview.error} retrying={preview.isFetching} onRetry={() => void preview.refetch()} />}
            {file && preview.data && previewCurrent && (
              <>
                <p data-testid="preview-summary" className="text-sm">
                  {previewCountsLine(preview.data, formatMoney, groupCurrency)}
                </p>
                {preview.data.file_errors.map((f) => (
                  <p key={f.code} role="alert" className="break-words text-sm text-danger">
                    {f.message}
                  </p>
                ))}
                {!preview.data.clean && <p className="text-sm text-danger">Fix the columns or values until every line reads. Save stays off until then.</p>}
                {desktop ? <PreviewTable rows={preview.data.rows} currency={groupCurrency} /> : <PreviewCards rows={preview.data.rows} currency={groupCurrency} />}
              </>
            )}
          </div>
        </>
      )}

      <div className="flex flex-wrap items-center justify-end gap-3">
        {(blockers.length > 0 || waiting) && (
          <div data-testid="save-blockers" role="status" className="flex min-w-0 basis-full flex-wrap items-center gap-x-3 gap-y-1 text-sm">
            {blockers.length > 0 && <span className="text-muted">Before you can save:</span>}
            {blockers.map((b) => (
              <button key={`${b.field}-${b.label}`} type="button" className="min-h-8 break-words text-left text-primary underline" onClick={() => jumpTo(b.field)}>
                {b.label}
              </button>
            ))}
            {waiting && <span className="text-muted">{waiting}</span>}
          </div>
        )}
        {saveError && (
          <p role="alert" data-testid="save-error" className="min-w-0 flex-1 break-words text-sm text-danger">
            {saveError}
          </p>
        )}
        <Button onClick={props.onCancel} disabled={saving}>
          Cancel
        </Button>
        <Button variant="primary" data-testid="save-format" disabled={!saveEnabled} onClick={() => void save()}>
          {saving ? "Saving…" : "Save"}
        </Button>
      </div>
    </section>
  );
}
