// Ticket 042: Settings → Bank formats — list, rename, edit against a file, delete.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { api, ApiError, type BankFormat, type GroupDetail } from "../api";
import { useServerZone } from "../auth";
import { INPUT, LoadFailure, LoadingBlock } from "../components/ui";
import { dateInZone } from "../lib/dates";
import BankFormatWizard from "./BankFormatWizard";

const errorText = (e: unknown, fallback: string) => (e instanceof ApiError ? e.detail || e.code : fallback);

function Rename({ group, format, onClose }: { group: GroupDetail; format: BankFormat; onClose: () => void }) {
  const qc = useQueryClient();
  const [name, setName] = useState(format.name);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const save = async () => {
    setSaving(true);
    setError(null);
    try {
      await api("PATCH", `/groups/${group.id}/bank-formats/${format.id}/`, { name });
      await qc.invalidateQueries({ queryKey: ["bank-formats", group.id] });
      onClose();
    } catch (e) {
      setError(errorText(e, "Could not rename"));
    } finally {
      setSaving(false);
    }
  };
  return (
    <form
      className="space-y-2 rounded-md bg-sunken p-3"
      aria-label={`Rename ${format.name}`}
      onSubmit={(e) => {
        e.preventDefault();
        void save();
      }}
    >
      <label className="block">
        <span className="text-sm text-muted">Bank name</span>
        <input data-testid="rename-format" className={INPUT} maxLength={60} value={name} onChange={(e) => setName(e.target.value)} />
      </label>
      <div className="flex gap-2">
        <button type="submit" className="min-h-11 px-3 text-primary" disabled={saving}>
          Save
        </button>
        <button type="button" className="min-h-11 px-3" onClick={onClose}>
          Cancel
        </button>
      </div>
      {error && (
        <p role="alert" className="break-words text-sm text-danger">
          {error}
        </p>
      )}
    </form>
  );
}

export default function BankFormats({ group }: { group: GroupDetail }) {
  const qc = useQueryClient();
  const zone = useServerZone();
  const list = useQuery({ queryKey: ["bank-formats", group.id], queryFn: () => api<BankFormat[]>("GET", `/groups/${group.id}/bank-formats/`) });
  const [renaming, setRenaming] = useState<number | null>(null);
  const [confirm, setConfirm] = useState<number | null>(null);
  const [editing, setEditing] = useState<{ format: BankFormat; file: File } | null>(null);
  const [rowError, setRowError] = useState<{ id: number; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);

  if (list.isError) return <LoadFailure label="bank formats" error={list.error} retrying={list.isFetching} onRetry={() => void list.refetch()} />;
  if (!list.data) return <LoadingBlock label="bank formats" />;

  const remove = async (id: number) => {
    setBusy(true);
    setRowError(null);
    try {
      await api("DELETE", `/groups/${group.id}/bank-formats/${id}/`);
      setConfirm(null);
      await qc.invalidateQueries({ queryKey: ["bank-formats", group.id] });
    } catch (e) {
      setRowError({ id, text: errorText(e, "Could not delete") });
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-2" data-testid="bank-formats">
      <h2 className="font-heading text-lg font-semibold">Bank formats</h2>
      {list.isSuccess && list.data.length === 0 && <p className="text-sm text-muted">None yet. Upload a CSV from a bank other than Revolut or Wise to set one up.</p>}
      {notice && <p className="text-sm text-muted">{notice}</p>}
      <ul className="space-y-2">
        {list.data.map((f) => (
          <li key={f.id} data-testid="bank-format" className="space-y-2">
            <div className="flex flex-wrap items-center gap-2">
              <span className="min-w-0 flex-1 break-words">
                <span className="font-medium">{f.name}</span>
                <span className="block text-xs text-muted">
                  {f.columns.join(" · ")}
                  {f.last_used_at ? ` · last used ${dateInZone(f.last_used_at, zone)}` : ""}
                </span>
              </span>
              <button type="button" className="min-h-11 px-2 text-primary" onClick={() => setRenaming(f.id)}>
                Rename
              </button>
              <label className="min-h-11 cursor-pointer content-center px-2 text-primary">
                Edit
                <input
                  type="file"
                  accept=".csv,text/csv"
                  aria-label={`Edit ${f.name} with a file from this bank`}
                  className="sr-only"
                  onChange={(e) => {
                    const file = e.target.files?.[0];
                    if (file) setEditing({ format: f, file });
                    e.target.value = "";
                  }}
                />
              </label>
              <button type="button" className="min-h-11 px-2 text-danger" onClick={() => setConfirm(f.id)}>
                Delete
              </button>
            </div>
            {renaming === f.id && <Rename group={group} format={f} onClose={() => setRenaming(null)} />}
            {confirm === f.id && (
              <div className="space-y-2 rounded-md bg-sunken p-3">
                <p className="text-sm">Delete {f.name}? Files from this bank will open the wizard again. Rows already imported stay.</p>
                <div className="flex gap-2">
                  <button type="button" data-testid="confirm-delete-format" className="min-h-11 px-3 text-danger" disabled={busy} onClick={() => void remove(f.id)}>
                    Delete
                  </button>
                  <button type="button" className="min-h-11 px-3" onClick={() => setConfirm(null)}>
                    Cancel
                  </button>
                </div>
              </div>
            )}
            {rowError?.id === f.id && (
              <p role="alert" className="break-words text-sm text-danger">
                {rowError.text}
              </p>
            )}
          </li>
        ))}
      </ul>
      {editing && (
        <BankFormatWizard
          group={group}
          file={editing.file}
          mode={{ kind: "edit", format: editing.format }}
          stage={false}
          onDone={() => {
            setNotice(`${editing.format.name} saved.`);
            setEditing(null);
          }}
          onClose={() => setEditing(null)}
        />
      )}
    </div>
  );
}
