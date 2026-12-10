// Ticket 053: the bank format wizard on desktop. The file as a real table with a role dropdown
// above each column, the parsed preview under it; state and requests are the phone wizard's
// (`pages/useBankFormatWizard.ts`), so the sent mapping is the same.
import type { BankPreview } from "../../api";
import { Button, LoadFailure, LoadingBlock } from "../../components/ui";
import { cellErrorText, COLUMN_ROLES, DATE_FORMATS, DELIMITERS, ENCODINGS, previewCountsLine, roleOf, THOUSANDS, withRole, type ColumnRole, type MappingState } from "../../lib/bankFormats";
import { formatMoney } from "../../lib/money";
import { useBankFormatWizard, type WizardProps } from "../../pages/useBankFormatWizard";
import DataTable, { type Column } from "../ui/DataTable";

const FIELD = "h-10 w-full min-w-0 rounded-sm border border-line bg-card px-2 text-sm text-ink";
const LABEL = "flex min-w-0 flex-col gap-1 text-xs text-muted";

type PreviewRow = BankPreview["rows"][number];

const KIND: Record<PreviewRow["kind"], string> = { out: "Money out", in: "Money in — skipped", ignored: "Skipped", error: "Cannot read" };

function previewColumns(): Column<PreviewRow>[] {
  return [
    { id: "line", header: "Line", width: "4rem", align: "end", cell: (r) => r.line },
    { id: "kind", header: "Kind", width: "10rem", cell: (r) => <span className={r.kind === "error" ? "text-danger" : r.kind === "out" ? "" : "text-muted"}>{KIND[r.kind]}</span> },
    { id: "date", header: "Date", width: "8rem", cell: (r) => r.date ?? "" },
    { id: "amount", header: "Amount", width: "8rem", align: "end", cell: (r) => (r.amount_cents === null ? "" : formatMoney(r.amount_cents)) },
    { id: "currency", header: "Currency", width: "5rem", cell: (r) => r.currency ?? "" },
    {
      id: "description",
      header: "Description",
      cell: (r) => (
        <span className="block min-w-0 break-words">
          {r.description}
          {r.errors.map((e, i) => (
            <span key={i} role="alert" data-testid="cell-error" className="block text-xs text-danger">
              {e.column} “{e.value}”: {cellErrorText(e.code)}
            </span>
          ))}
        </span>
      ),
    },
    { id: "merchant", header: "Shop", width: "12rem", cell: (r) => r.merchant ?? "" },
  ];
}

export default function DesktopBankFormatWizard(props: WizardProps) {
  const { group, mode, stage, onClose } = props;
  const w = useBankFormatWizard(props);
  const { name, setName, encoding, setEncoding, delimiter, setDelimiter, setHeaderRow, state, setState, set, saving, saved, saveError, sniff, preview, effectiveHeader, columns, lineChoices, saveEnabled, save, title, missing } = w;
  const lines = (sniff.data?.lines ?? []).filter((l) => effectiveHeader === null || l.line > effectiveHeader);
  const pick = (column: string, role: ColumnRole) => setState((s) => (s ? withRole(s, column, role) : s));

  return (
    <section aria-label={title} data-testid="bank-format-wizard" className="flex flex-col gap-4">
      <div className="flex items-center justify-between gap-3">
        <div>
          <h2 className="font-heading text-lg font-semibold">{title}</h2>
          <p className="text-sm text-muted">
            {mode.kind === "create" ? "We don’t know this bank yet. Map it once; next time a file with the same columns is read automatically. " : ""}
            Pick what each column holds above it.
          </p>
        </div>
        <Button onClick={onClose} disabled={saving}>
          Cancel
        </Button>
      </div>

      {sniff.isPending && <LoadingBlock label="the file" />}
      {sniff.isError && <LoadFailure label="the file" error={sniff.error} retrying={sniff.isFetching} onRetry={() => void sniff.refetch()} />}

      {sniff.isSuccess && state && (
        <>
          <div role="group" aria-label="File settings" className="grid grid-cols-8 items-end gap-3 rounded-card border border-line bg-card p-3">
            <label className={`${LABEL} col-span-2`}>
              Bank name
              <input data-testid="format-name" className={FIELD} maxLength={60} placeholder="e.g. Intesa Sanpaolo" value={name} onChange={(e) => setName(e.target.value)} />
            </label>
            <label className={LABEL}>
              Text encoding
              <select aria-label="Text encoding" className={FIELD} value={encoding} onChange={(e) => setEncoding(e.target.value)}>
                {ENCODINGS.map((d) => (
                  <option key={d.label} value={d.value}>
                    {d.label}
                  </option>
                ))}
              </select>
            </label>
            <label className={LABEL}>
              Separator
              <select aria-label="Separator" className={FIELD} value={delimiter || sniff.data.delimiter} onChange={(e) => setDelimiter(e.target.value)}>
                {DELIMITERS.map((d) => (
                  <option key={d.label} value={d.value}>
                    {d.label}
                  </option>
                ))}
              </select>
            </label>
            <label className={LABEL}>
              Column names on line
              <select aria-label="Header line" className={FIELD} value={effectiveHeader ?? ""} onChange={(e) => setHeaderRow(e.target.value ? Number(e.target.value) : null)}>
                <option value="">Choose a line</option>
                {lineChoices.map((n) => (
                  <option key={n} value={n}>
                    {n}
                  </option>
                ))}
              </select>
            </label>
            <label className={LABEL}>
              Date format
              <select aria-label="Date format" className={FIELD} value={state.dateFormat} onChange={(e) => set({ dateFormat: e.target.value })}>
                <option value="">Choose a format</option>
                {DATE_FORMATS.map((f) => (
                  <option key={f} value={f}>
                    {f}
                  </option>
                ))}
              </select>
            </label>
            <label className={LABEL}>
              Decimal
              <select aria-label="Decimal separator" className={FIELD} value={state.decimal} onChange={(e) => set({ decimal: e.target.value })}>
                <option value="">Choose</option>
                <option value=",">Comma 12,50</option>
                <option value=".">Dot 12.50</option>
              </select>
            </label>
            <label className={LABEL}>
              Thousands
              <select aria-label="Thousands separator" className={FIELD} value={state.thousands} onChange={(e) => set({ thousands: e.target.value })}>
                {THOUSANDS.map((t) => (
                  <option key={t.label} value={t.value}>
                    {t.label}
                  </option>
                ))}
              </select>
            </label>
            {state.amountMode === "signed" && (
              <label className={`${LABEL} col-span-2`}>
                Money out is
                <select aria-label="Money out is" className={FIELD} value={state.moneyOut} onChange={(e) => set({ moneyOut: e.target.value as MappingState["moneyOut"] })}>
                  <option value="negative">Negative (−12,50)</option>
                  <option value="positive">Positive (12,50)</option>
                </select>
              </label>
            )}
          </div>

          {sniff.data.header_row === null && effectiveHeader === null && <p className="text-sm text-danger">Choose the line that holds the column names.</p>}
          <p className="text-sm text-muted">
            {missing.length > 0 ? `Still needed: ${missing.join(", ")}. ` : ""}Without a Currency column every row is read as {group.currency}.
          </p>

          <div className="max-h-[60vh] overflow-auto rounded-card border border-line bg-card">
            <table aria-label="File" className="w-full border-collapse text-sm">
              <thead className="sticky top-0 z-10 bg-card">
                <tr>
                  <td className="w-12 px-2 pt-2" />
                  {columns.map((c) => (
                    <td key={c} className="min-w-32 px-2 pt-2 align-bottom">
                      <select aria-label={`Role of ${c}`} data-testid="column-role" className={FIELD} value={roleOf(state, c)} onChange={(e) => pick(c, e.target.value as ColumnRole)}>
                        {COLUMN_ROLES.map((r) => (
                          <option key={r.role} value={r.role}>
                            {r.label}
                          </option>
                        ))}
                      </select>
                    </td>
                  ))}
                </tr>
                <tr className="border-b border-line">
                  <th scope="col" className="h-(--table-row-height) px-2 text-right font-semibold text-muted">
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
                {lines.map((l) => (
                  <tr key={l.line} className="h-(--table-row-height-compact) border-b border-line-subtle last:border-b-0">
                    <td className="px-2 text-right tabular-nums text-muted">{l.line}</td>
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

          <div className="flex flex-col gap-2">
            <h3 className="font-heading text-md font-semibold">Preview</h3>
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
                <DataTable label="Preview" rows={preview.data.rows} rowKey={(r) => r.line} columns={previewColumns()} emptyText="No lines after the column names." />
              </>
            )}
          </div>

          <div className="flex items-center justify-end gap-3">
            {saveError && (
              <p role="alert" data-testid="save-error" className="break-words text-sm text-danger">
                {saveError}
              </p>
            )}
            <Button variant="primary" data-testid="save-format" disabled={!saveEnabled} onClick={() => void save()}>
              {saved ? "Upload again" : stage ? "Save and import" : "Save"}
            </Button>
          </div>
        </>
      )}
    </section>
  );
}
