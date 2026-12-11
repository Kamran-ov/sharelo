// Ticket 060 §10: Group › Import from bank — pick one of MY formats, choose the file, Import. A
// file whose columns differ from the format stops with the missing/new columns and "Edit format
// with this file". Nothing becomes an expense here: the rows wait in review below.
import { Link } from "react-router-dom";

import type { GroupDetail } from "../api";
import { useMe } from "../auth";
import FilePicker from "../components/FilePicker";
import Sheet from "../components/Sheet";
import { Button, QueryState } from "../components/ui";
import SidePanel from "../desktop/ui/SidePanel";
import BankFormatEditor from "./BankFormatEditor";
import { newFormatPath } from "./BankFormatsSettings";
import type { useBankImport } from "./useBankImport";

const SELECT = "min-h-11 w-full min-w-0 rounded-md border border-line bg-card px-2 text-sm text-ink";

export default function BankUploadForm({ group, bank, desktop = false }: { group: GroupDetail; bank: ReturnType<typeof useBankImport>; desktop?: boolean }) {
  const { data: me } = useMe();
  const { formats, formatId, chooseFormat, file, pickFile, startUpload, upload, fromDate, setFromDate, editor, setEditor, editWithFile, editorSaved } = bank;
  const here = `/g/${group.id}/bank-import`;

  if (!me?.profile)
    return (
      <p className="rounded-card border border-line bg-card p-3 text-sm" data-testid="bank-guest">
        Create an account to import bank files: your bank formats live in your account.
      </p>
    );

  const editorView = editor && (
    <BankFormatEditor
      key={editor.format.id}
      desktop={desktop}
      mode={{ kind: "edit", format: editor.format }}
      initialFile={editor.file}
      onSaved={() => void editorSaved()}
      onCancel={() => setEditor(null)}
    />
  );

  return (
    <div role="group" aria-label="Upload" className="space-y-3 rounded-card border border-line bg-card p-3" data-testid="bank-upload">
      <QueryState
        query={formats}
        label="your bank formats"
        empty={(rows) => rows.length === 0}
        emptyText={
          <p data-testid="no-bank-formats" className="text-sm">
            No bank formats yet.{" "}
            <Link to={newFormatPath(here)} className="text-primary underline" data-testid="create-format-link">
              Create one in Settings › Bank formats
            </Link>{" "}
            from a sample export of your bank, then come back here.
          </p>
        }
      >
        {(rows) => (
            <div className={`grid gap-3 ${desktop ? "grid-cols-[minmax(12rem,1fr)_2fr_auto] items-end" : "grid-cols-1"}`}>
              <label className="flex min-w-0 flex-col gap-1 text-sm text-muted">
                Bank format
                <select aria-label="Bank format" data-testid="bank-format-select" className={SELECT} value={formatId ?? ""} disabled={upload.busy} onChange={(e) => chooseFormat(Number(e.target.value))}>
                  {rows.map((f) => (
                    <option key={f.id} value={f.id}>
                      {f.name}
                    </option>
                  ))}
                </select>
              </label>
              <FilePicker label="Bank file" file={file} onFile={pickFile} disabled={upload.busy} testId="bank-file" />
              <label className="flex min-w-0 flex-col gap-1 text-sm text-muted">
                Import from (optional)
                <input type="date" data-testid="from-date" value={fromDate} disabled={upload.busy} className={SELECT} onChange={(e) => setFromDate(e.target.value)} />
              </label>
            </div>
        )}
      </QueryState>
      {formats.data && formats.data.length > 0 && (
        <div className="flex flex-wrap items-center gap-3">
          <Button variant="primary" data-testid="bank-import-file" disabled={upload.busy || file === null || formatId === null} onClick={() => void startUpload()}>
            {upload.busy ? "Reading the file…" : "Import"}
          </Button>
          <Link to="/settings/bank-formats" className="min-h-11 content-center text-sm text-primary">
            Manage bank formats
          </Link>
        </div>
      )}
      {upload.line && (
        <p data-testid="upload-result" className="text-sm text-muted">
          {upload.line}
        </p>
      )}
      {upload.mismatch && (
        <div role="alert" data-testid="format-mismatch" className="space-y-1 rounded-md bg-highlight-soft p-3 text-sm">
          {upload.mismatch.map((line) => (
            <p key={line} className="break-words">
              {line}
            </p>
          ))}
        </div>
      )}
      {upload.error && (
        <p role="alert" data-testid="upload-error" className="break-words text-sm text-danger">
          {upload.error}
        </p>
      )}
      {upload.editable && file && (
        <Button data-testid="edit-format-with-file" onClick={() => editWithFile(upload.editable!)}>
          Edit format with this file
        </Button>
      )}
      {editor &&
        (desktop ? (
          <SidePanel title={`Edit ${editor.format.name}`} onClose={() => setEditor(null)}>
            {editorView}
          </SidePanel>
        ) : (
          <Sheet title={`Edit ${editor.format.name}`} onClose={() => setEditor(null)}>
            {editorView}
          </Sheet>
        ))}
    </div>
  );
}
