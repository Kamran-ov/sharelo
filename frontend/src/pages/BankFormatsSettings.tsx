// Ticket 060: Settings › Bank formats — MY formats (each person has their own banks). List,
// create, edit, delete with confirm. Phone page `/settings/bank-formats`; on desktop the same
// list is the `bank-formats` section of `/settings`.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, Navigate } from "react-router-dom";

import { api, ApiError, type BankFormat } from "../api";
import { useMe, useServerZone } from "../auth";
import Icon from "../components/Icon";
import { Button, LoadingBlock, QueryState } from "../components/ui";
import { dateInZone } from "../lib/dates";
import { bankFormatsKey } from "./useBankFormatEditor";

export const BANK_FORMATS_HOME = "/settings/bank-formats";
export const newFormatPath = (from?: string) => `${BANK_FORMATS_HOME}/new${from ? `?from=${encodeURIComponent(from)}` : ""}`;
export const editFormatPath = (id: number) => `${BANK_FORMATS_HOME}/${id}`;

const errorText = (e: unknown) => (e instanceof ApiError ? e.detail || e.code : "Could not delete");

export function useMyBankFormats(enabled = true) {
  return useQuery({ queryKey: bankFormatsKey, queryFn: () => api<BankFormat[]>("GET", "/bank-formats/"), enabled });
}

function usedText(f: BankFormat): string {
  return f.imports_count === 0 ? "not used yet" : `used in ${f.imports_count} import${f.imports_count === 1 ? "" : "s"}`;
}

export function BankFormatsList({ desktop = false }: { desktop?: boolean }) {
  const qc = useQueryClient();
  const zone = useServerZone();
  const list = useMyBankFormats();
  const [confirm, setConfirm] = useState<BankFormat | null>(null);
  const [busy, setBusy] = useState(false);
  const [rowError, setRowError] = useState<{ id: number; text: string } | null>(null);

  const remove = async (f: BankFormat) => {
    setBusy(true);
    setRowError(null);
    try {
      await api("DELETE", `/bank-formats/${f.id}/`);
      setConfirm(null);
      await qc.invalidateQueries({ queryKey: bankFormatsKey });
    } catch (e) {
      setConfirm(null);
      setRowError({ id: f.id, text: errorText(e) });
    } finally {
      setBusy(false);
    }
  };

  const lastUsed = (f: BankFormat) => (f.last_used_at ? dateInZone(f.last_used_at, zone) : "never");

  return (
    <div className="space-y-3" data-testid="bank-formats">
      <p className="text-sm text-muted">
        Each bank you import from is a format you make once from a sample export. Formats are yours: nobody else in your groups sees them. Importing into a group uses one of them and always ends in review.
      </p>
      <Link to={newFormatPath()} data-testid="create-format" className="inline-flex min-h-11 items-center gap-2 rounded-md bg-primary px-4 font-medium text-on-primary">
        <Icon name="plus" size={18} />
        Create format
      </Link>
      <QueryState
        query={list}
        label="your bank formats"
        empty={(rows) => rows.length === 0}
        emptyText={
          <p className="text-sm text-muted" data-testid="no-formats">
            No bank formats yet.
          </p>
        }
      >
        {(rows) =>
          desktop ? (
            <table aria-label="Bank formats" className="w-full max-w-4xl border-collapse text-sm">
              <thead>
                <tr className="border-b border-line text-left text-muted">
                  {["Name", "File", "Columns", "Last used", "Imports", ""].map((h) => (
                    <th key={h} scope="col" className="h-(--table-row-height) px-2 font-semibold">
                      {h}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {rows.map((f) => (
                  <tr key={f.id} data-testid="format-row" className="border-b border-line-subtle align-middle">
                    <td className="break-words px-2 py-2 font-medium">{f.name}</td>
                    <td className="px-2 uppercase">{f.file_type}</td>
                    <td className="px-2 tabular-nums">{f.column_count}</td>
                    <td className="whitespace-nowrap px-2 tabular-nums">{lastUsed(f)}</td>
                    <td className="px-2">{usedText(f)}</td>
                    <td className="px-2">
                      <span className="flex justify-end gap-2">
                        <Link to={editFormatPath(f.id)} className="min-h-11 content-center px-2 text-primary" aria-label={`Edit ${f.name}`}>
                          Edit
                        </Link>
                        <Button aria-label={`Delete ${f.name}`} disabled={busy} onClick={() => setConfirm(f)}>
                          Delete
                        </Button>
                      </span>
                      {rowError?.id === f.id && (
                        <span role="alert" className="block text-danger">
                          {rowError.text}
                        </span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : (
            <ul className="space-y-2">
              {rows.map((f) => (
                <li key={f.id} data-testid="format-row" className="space-y-1 rounded-card border border-line bg-card p-3">
                  <div className="break-words font-medium">{f.name}</div>
                  <div className="text-sm text-muted">
                    {f.file_type.toUpperCase()} · {f.column_count} columns · last used {lastUsed(f)} · {usedText(f)}
                  </div>
                  <div className="flex gap-2">
                    <Link to={editFormatPath(f.id)} className="min-h-11 content-center px-2 text-primary" aria-label={`Edit ${f.name}`}>
                      Edit
                    </Link>
                    <Button aria-label={`Delete ${f.name}`} disabled={busy} onClick={() => setConfirm(f)}>
                      Delete
                    </Button>
                  </div>
                  {rowError?.id === f.id && (
                    <p role="alert" className="break-words text-sm text-danger">
                      {rowError.text}
                    </p>
                  )}
                </li>
              ))}
            </ul>
          )
        }
      </QueryState>
      {confirm && (
        <div role="alertdialog" aria-label={`Delete ${confirm.name}?`} data-testid="confirm-delete-format" className="max-w-xl space-y-2 rounded-card border border-danger bg-card p-3">
          <p className="break-words">
            Delete {confirm.name}? Rows you already imported with it stay as they are; only the format goes.
          </p>
          <div className="flex gap-2">
            <Button variant="danger" disabled={busy} onClick={() => void remove(confirm)}>
              Delete
            </Button>
            <Button disabled={busy} onClick={() => setConfirm(null)}>
              Cancel
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}

export default function BankFormatsSettings() {
  const { data: me } = useMe();
  // load-state: the shell's me query; RequireAccess already shows its failure.
  if (!me) return <LoadingBlock label="settings" className="m-5" />;
  if (!me.profile) return <Navigate to="/groups" replace />;
  return (
    <main className="space-y-4 px-5 pb-8 pt-5" data-testid="bank-formats-page">
      <header className="flex items-center gap-2">
        <Link to="/settings" aria-label="Back to settings" className="flex size-11 items-center justify-center rounded-md text-muted">
          <Icon name="chevronLeft" />
        </Link>
        <h1 className="font-heading text-xl font-semibold">Bank formats</h1>
      </header>
      <BankFormatsList />
    </main>
  );
}
