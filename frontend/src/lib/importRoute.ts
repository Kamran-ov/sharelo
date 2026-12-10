// The app-level Import page (058): which import and which group live in the URL only,
// `/import?source=splitwise-api|splitwise-csv|bank&group=<id>`, so old links redirect into it.
import type { Target } from "./splitwiseApi";

export const IMPORT_SOURCES = ["splitwise-api", "splitwise-csv", "bank"] as const;
export type ImportSource = (typeof IMPORT_SOURCES)[number];

export interface ImportChoice {
  source: ImportSource | null;
  group: number | null;
}

const positiveInt = (v: string | null): number | null => (v !== null && /^[1-9]\d{0,9}$/.test(v) ? Number(v) : null);

export function readImport(params: URLSearchParams): ImportChoice {
  const s = params.get("source");
  return { source: (IMPORT_SOURCES as readonly string[]).includes(s ?? "") ? (s as ImportSource) : null, group: positiveInt(params.get("group")) };
}

export function importPath(source: ImportSource | null, group?: number | null): string {
  const q = new URLSearchParams();
  if (source) q.set("source", source);
  if (group) q.set("group", String(group));
  const s = q.toString();
  return s ? `/import?${s}` : "/import";
}

/** Where a pre-058 Splitwise URL now leads (its other query parameters are kept). */
export function legacyImportRedirect(kind: "splitwise-api" | "splitwise-csv", groupId: string | undefined, search: string): string {
  const q = new URLSearchParams(search);
  q.set("source", kind);
  const g = positiveInt(groupId ?? null);
  if (g) q.set("group", String(g));
  return `/import?${q.toString()}`;
}

/** A newly ticked Splitwise group goes into a new group, or into `?group=` when one is chosen. */
export function defaultTarget(name: string, currency: string, preselect: number | null): Target {
  return preselect ? { kind: "existing", groupId: preselect } : { kind: "new", name, currency };
}

export const SOURCE_LABEL: Record<ImportSource, string> = {
  "splitwise-api": "Splitwise, with your API key",
  "splitwise-csv": "Splitwise CSV file",
  bank: "Bank file",
};
