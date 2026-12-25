import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";

import { api, ApiError, type OwnAccountName } from "../api";
import { Button, ErrorText, Field, QueryState } from "./ui";

const KEY = ["own-account-names"];

/** Ticket 064: my own names and account numbers; bank rows about them are suggested as Skip. */
export default function OwnNames() {
  const qc = useQueryClient();
  const names = useQuery({ queryKey: KEY, queryFn: () => api<OwnAccountName[]>("GET", "/account/own-names/") });
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const run = async (call: () => Promise<unknown>): Promise<boolean> => {
    setBusy(true);
    setError(null);
    try {
      await call();
      // The review's suggestions depend on this list, in every group.
      await Promise.all([qc.invalidateQueries({ queryKey: KEY }), qc.invalidateQueries({ queryKey: ["bank-rows"] })]);
      return true;
    } catch (e) {
      setError(e instanceof ApiError ? e.detail || e.code : "Something went wrong");
      return false;
    } finally {
      setBusy(false);
    }
  };
  const add = async (e: FormEvent) => {
    e.preventDefault();
    if (await run(() => api("POST", "/account/own-names/", { text }))) setText("");
  };
  return (
    <div className="space-y-3" data-testid="own-names">
      <p className="text-sm text-muted">
        Bank rows with one of these are suggested as Skip, “Transfer between my own accounts”. Only you see this list, and it only affects files you import.
      </p>
      <QueryState query={names} label="your names and accounts" empty={(rows) => rows.length === 0} emptyText="None yet.">
        {(rows) => (
          <ul className="space-y-1">
            {rows.map((n) => (
              <li key={n.id} data-testid="own-name" className="flex items-center gap-2">
                <span className="min-w-0 flex-1 break-words">{n.text}</span>
                <button type="button" className="min-h-11 px-2 text-danger disabled:opacity-50" disabled={busy} aria-label={`Remove ${n.text}`} onClick={() => void run(() => api("DELETE", `/account/own-names/${n.id}/`))}>
                  Remove
                </button>
              </li>
            ))}
          </ul>
        )}
      </QueryState>
      <form className="space-y-3" onSubmit={add}>
        <Field label="Name or account number" value={text} maxLength={100} required onChange={(e) => setText(e.target.value)} data-testid="own-name-input" />
        <p className="text-xs text-muted">
          Write it exactly as the bank does, for example “To KAMRAN H”; add each form separately. For an account number in its own column, give that column the Hint role in the bank format.
        </p>
        <Button type="submit" disabled={busy || !text.trim()}>
          Add
        </Button>
        {error && <ErrorText>{error}</ErrorText>}
      </form>
    </div>
  );
}
