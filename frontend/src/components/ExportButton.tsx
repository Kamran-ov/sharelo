// Ticket 072: "Export" on Expenses, Compare people and Year in review, one component for both
// layouts. The phone opens a sheet and offers the file to its share sheet where it can ("Save to
// Files", or send it to somebody); the desktop opens the side panel and always downloads.
import { useCallback, useState } from "react";

import { apiFile } from "../api";
import SidePanel from "../desktop/ui/SidePanel";
import { useIsDesktop } from "../desktop/useIsDesktop";
import { defaultSeparator, exportPath, type ExportSource, type FileKind, type Separator } from "../lib/exportFile";
import { downloadFile, shareFile } from "../lib/share";
import { errorText } from "../pages/useExpenseActions";
import Icon from "./Icon";
import Sheet from "./Sheet";
import Toast from "./Toast";
import { Button, ErrorText, Segmented } from "./ui";

type Props = {
  source: ExportSource;
  /** What will be in the file, in the page's own words and figures. */
  what: string;
  label?: string;
  disabled?: boolean;
  /** The list has payments a CSV can include. */
  payments?: boolean;
  /** Only the icon, beside other buttons on the phone. */
  compact?: boolean;
};

export default function ExportButton({ label = "Export", disabled, compact, ...form }: Props) {
  const desktop = useIsDesktop();
  const [open, setOpen] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const close = () => setOpen(false);
  const closeNotice = useCallback(() => setNotice(null), []);
  const done = (message: string | null) => {
    setOpen(false);
    setNotice(message);
  };
  const body = <ExportForm {...form} share={!desktop} onDone={done} />;
  return (
    <>
      {compact ? (
        <button
          type="button"
          aria-label={label}
          disabled={disabled}
          className="flex size-11 shrink-0 items-center justify-center rounded-md border border-line bg-card text-ink disabled:opacity-50"
          onClick={() => setOpen(true)}
        >
          <Icon name="download" size={20} />
        </button>
      ) : (
        <Button disabled={disabled} className="shrink-0" onClick={() => setOpen(true)}>
          <Icon name="download" size={18} />
          {label}
        </Button>
      )}
      {open &&
        (desktop ? (
          <SidePanel title={label} onClose={close}>
            {body}
          </SidePanel>
        ) : (
          <Sheet title={label} onClose={close}>
            {body}
          </Sheet>
        ))}
      {notice && <Toast message={notice} onDone={closeNotice} />}
    </>
  );
}

function ExportForm({ source, what, payments = false, share, onDone }: Pick<Props, "source" | "what" | "payments"> & { share: boolean; onDone: (notice: string | null) => void }) {
  const [file, setFile] = useState<FileKind>("xlsx");
  const [separator, setSeparator] = useState<Separator>(() => defaultSeparator(navigator.language));
  const [withPayments, setWithPayments] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const run = async () => {
    setBusy(true);
    setError(null);
    try {
      const { blob, name } = await apiFile(exportPath(source, { file, separator, payments: payments && withPayments }));
      if (!share) downloadFile(blob, name);
      const outcome = share ? await shareFile(blob, name) : "downloaded";
      if (outcome === "cancelled") return; // the form stays: maybe another format
      onDone(outcome === "downloaded" ? `Downloaded ${name}` : null);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-4" data-testid="export-form">
      <p className="break-words text-md" data-testid="export-what">
        {what}
      </p>
      <Segmented
        label="File"
        options={[
          { value: "xlsx", label: "Excel" },
          { value: "csv", label: "CSV" },
        ]}
        value={file}
        onChange={setFile}
      />
      {file === "csv" && (
        <>
          <Segmented
            label="Separator"
            options={[
              { value: "comma", label: "Comma · 12.50" },
              { value: "semicolon", label: "Semicolon · 12,50" },
            ]}
            value={separator}
            onChange={setSeparator}
          />
          <p className="text-sm text-muted">If everything lands in one column in your Excel, choose the other one.</p>
          {payments && (
            <label className="flex min-h-11 items-center gap-3 text-md">
              <input type="checkbox" className="size-5 shrink-0" checked={withPayments} onChange={(e) => setWithPayments(e.target.checked)} />
              <span className="min-w-0">
                Include payments
                <span className="block text-sm text-muted">Only the dates of your filters apply to them.</span>
              </span>
            </label>
          )}
        </>
      )}
      <Button variant="primary" className="w-full" disabled={busy} onClick={() => void run()}>
        {busy ? "Making the file…" : "Export"}
      </Button>
      {error && <ErrorText>{error}</ErrorText>}
    </div>
  );
}
