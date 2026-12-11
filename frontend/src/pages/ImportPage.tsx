import { useQuery } from "@tanstack/react-query";
import { Link, Navigate, useLocation, useParams, useSearchParams } from "react-router-dom";

import { api, type GroupDetail, type GroupSummary } from "../api";
import { useMe } from "../auth";
import Icon from "../components/Icon";
import { Card, INPUT, LoadingBlock, QueryState, segItem, SEG_TRACK_WRAP } from "../components/ui";
import DesktopSplitwiseApiImport from "../desktop/screens/DesktopSplitwiseApiImport";
import DesktopSplitwiseImport from "../desktop/screens/DesktopSplitwiseImport";
import { IMPORT_SOURCES, importPath, legacyImportRedirect, readImport, SOURCE_LABEL, type ImportSource } from "../lib/importRoute";
import { groupKey } from "./GroupShell";
import SplitwiseApiImport from "./SplitwiseApiImport";
import SplitwiseImport from "./SplitwiseImport";

const HINT: Record<ImportSource, string> = {
  "splitwise-api": "Exact: who paid and who owes for every row, one or many groups at once.",
  "splitwise-csv": "The spreadsheet Splitwise exports for one group, into a group you already have.",
  bank: "A file from your bank, read with one of your bank formats (Settings › Bank formats), reviewed row by row inside one group.",
};

/**
 * The app-level Import page (058): Splitwise (API key or CSV) and the way to a group's bank import.
 * Which import and which group live only in the URL (`lib/importRoute.ts`).
 */
export default function ImportPage({ desktop = false }: { desktop?: boolean }) {
  const { data: me } = useMe();
  const [params, setParams] = useSearchParams();
  const { source, group } = readImport(params);
  // load-state: the shell's me query; RequireAccess already shows its failure.
  if (!me) return <LoadingBlock label="import" className="m-5" />;
  if (!me.profile) return <Navigate to="/groups" replace />;
  const choose = (s: ImportSource) => {
    const next = new URLSearchParams(params);
    next.set("source", s);
    setParams(next);
  };
  const setGroup = (id: number | null) => {
    const next = new URLSearchParams(params);
    if (id) next.set("group", String(id));
    else next.delete("group");
    setParams(next, { replace: true });
  };
  return (
    <main className={desktop ? "flex flex-col gap-4 pt-4 pb-10" : "space-y-4 px-5 pb-8 pt-5"} data-desktop-screen="import" data-testid="import-page">
      <header className="flex items-center gap-2">
        {!desktop && (
          <Link to="/groups" aria-label="Back to groups" className="flex size-11 items-center justify-center rounded-md text-muted">
            <Icon name="chevronLeft" />
          </Link>
        )}
        <h1 className="font-heading text-xl font-semibold">Import</h1>
      </header>
      <div className={`${SEG_TRACK_WRAP} ${desktop ? "max-w-[720px] grid-cols-3" : ""}`} role="group" aria-label="What to import">
        {IMPORT_SOURCES.map((s) => (
          <button key={s} type="button" aria-pressed={source === s} className={segItem(source === s)} data-testid={`import-source-${s}`} onClick={() => choose(s)}>
            {SOURCE_LABEL[s]}
          </button>
        ))}
      </div>
      {source === null && (
        <Card className="space-y-2 p-4" data-testid="import-choose">
          {IMPORT_SOURCES.map((s) => (
            <p key={s} className="text-sm">
              <span className="font-semibold">{SOURCE_LABEL[s]}:</span> <span className="text-muted">{HINT[s]}</span>
            </p>
          ))}
        </Card>
      )}
      {source === "splitwise-api" && (desktop ? <DesktopSplitwiseApiImport /> : <SplitwiseApiImport />)}
      {source === "splitwise-csv" && (
        <>
          <GroupPicker value={group} onChange={setGroup} label="Into which group?" />
          {group !== null && <CsvForGroup id={group} desktop={desktop} />}
        </>
      )}
      {source === "bank" && (
        <>
          <GroupPicker value={group} onChange={setGroup} label="Which group is the bank file for?" />
          {group !== null && (
            <Link to={`/g/${group}/bank-import`} className="inline-flex min-h-11 items-center gap-2 font-medium text-primary underline" data-testid="import-open-bank">
              Open the bank import of this group
              <Icon name="chevronRight" size={18} />
            </Link>
          )}
        </>
      )}
    </main>
  );
}

function GroupPicker({ value, onChange, label }: { value: number | null; onChange: (id: number | null) => void; label: string }) {
  const groups = useQuery({ queryKey: ["groups"], queryFn: () => api<GroupSummary[]>("GET", "/groups/") });
  return (
    <QueryState query={groups} label="your groups">
      {(rows) => (
        <label className="block max-w-[480px] space-y-1">
          <span className="text-sm text-muted">{label}</span>
          <select className={INPUT} value={value ?? ""} data-testid="import-group" onChange={(e) => onChange(e.target.value ? Number(e.target.value) : null)}>
            <option value="">Pick a group</option>
            {rows.map((g) => (
              <option key={g.id} value={g.id}>
                {g.name}
              </option>
            ))}
          </select>
        </label>
      )}
    </QueryState>
  );
}

function CsvForGroup({ id, desktop }: { id: number; desktop: boolean }) {
  const detail = useQuery({ queryKey: groupKey(String(id)), queryFn: () => api<GroupDetail>("GET", `/groups/${id}/`) });
  return (
    <QueryState query={detail} label="the group">
      {(g) => (desktop ? <DesktopSplitwiseImport group={g} key={g.id} /> : <SplitwiseImport group={g} key={g.id} />)}
    </QueryState>
  );
}

/** `/import/splitwise` and `/g/:id/splitwise-import` from before 058. */
export function LegacyImportRedirect({ kind }: { kind: "splitwise-api" | "splitwise-csv" }) {
  const { id } = useParams();
  const { search } = useLocation();
  return <Navigate to={legacyImportRedirect(kind, id, search)} replace />;
}

export { importPath };
