import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link, useOutletContext } from "react-router-dom";

import { api, ApiError, type GroupDetail, type SplitwiseCsvImportResult, type SplitwiseCsvPreview, type SplitwisePeople } from "../api";
import { useMe } from "../auth";
import Icon from "../components/Icon";
import { HomeRatesNote, RatePrompt } from "../components/RatePrompt";
import { Button, Card, ErrorText, QueryState } from "../components/ui";
import { formatMoney } from "../lib/money";
import { manualRatesFor, type ManualRate } from "../lib/rates";
import { accountOptions } from "../lib/splitwiseApi";
import { groupKey } from "./GroupShell";
import {
  canGoToPreview,
  choiceFromSelect,
  chooseAll,
  choosablePeople,
  csvForm,
  importLine,
  initialMatches,
  isRememberedMatch,
  matchValue,
  markersPayload,
  peoplePayload,
  personalValue,
  type Markers,
  type Matches,
  type PersonalChoices,
} from "../lib/splitwiseImport";

const errorText = (e: unknown) => (e instanceof ApiError ? e.detail || e.code : "Something went wrong");
const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;
const signed = (cents: number) => (cents > 0 ? "+" : "") + formatMoney(cents);

type Step = "upload" | "match" | "advanced" | "preview" | "done";
type PersonalCounts = SplitwiseCsvPreview["counts"]["personal"];
type Balance = SplitwiseCsvPreview["balances"][number];
type Held = SplitwiseCsvPreview["only_ours"][number];

const STATUS_TEXT: Record<Balance["status"], string> = {
  ok: "Equal",
  ok_adjusted: "Equal after a 1-cent rounding fix",
  deleted_here: "Differs by rows you deleted here",
  diff: "Differs",
  not_compared: "Other currency, not compared",
};

function StatusCell({ b }: { b: Balance }) {
  if (b.status === "ok" || b.status === "ok_adjusted") return <span className="text-sm">✓ {STATUS_TEXT[b.status]}</span>;
  if (b.status === "not_compared") return <span className="text-sm text-muted">{STATUS_TEXT[b.status]}</span>;
  const tone = b.status === "diff" ? "text-danger" : "text-owe";
  return (
    <span className={`inline-flex items-center gap-1 text-sm ${tone}`}>
      <Icon name={b.status === "diff" ? "over" : "warning"} size={16} />
      {b.status === "diff" ? "✗ " : ""}
      {STATUS_TEXT[b.status]}
      {b.status === "deleted_here" ? ` (${signed(-b.deleted_cents)})` : ""}
    </span>
  );
}

function HeldList({ title, rows, testid }: { title: string; rows: Held[]; testid: string }) {
  if (rows.length === 0) return null; // load-state: props from a finished preview, not a query
  return (
    <div className="space-y-1" data-testid={testid}>
      <h3 className="font-semibold">{title}</h3>
      <ul className="space-y-1 text-sm">
        {rows.map((h, i) => (
          <li key={i} className="break-words">
            {h.date} · {h.description || (h.kind === "payment" ? "Payment" : "Expense")} · {formatMoney(h.amount_cents)} · {h.members.join(", ")}
          </li>
        ))}
      </ul>
    </div>
  );
}

export default function SplitwiseImport() {
  const group = useOutletContext<GroupDetail>();
  const { data: me } = useMe();
  const qc = useQueryClient();
  // 050: accounts that can be added, offered next to the members.
  const known = useQuery({
    queryKey: ["splitwise-people", "csv", group.id],
    queryFn: () => api<SplitwisePeople>("GET", `/splitwise/people/?group=${group.id}`),
  });
  const [step, setStep] = useState<Step>("upload");
  const [file, setFile] = useState<File | null>(null);
  const [summary, setSummary] = useState<SplitwiseCsvPreview | null>(null);
  const [preview, setPreview] = useState<SplitwiseCsvPreview | null>(null);
  const [matches, setMatches] = useState<Matches>({});
  const [dateOrder, setDateOrder] = useState<"dmy" | "mdy">("dmy");
  const [acceptDeleted, setAcceptDeleted] = useState(false);
  const [acceptOther, setAcceptOther] = useState(false);
  const [result, setResult] = useState<SplitwiseCsvImportResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [personal, setPersonal] = useState<PersonalChoices>({});
  const [markersOn, setMarkersOn] = useState(false);
  const [markers, setMarkers] = useState<Markers>({});
  const [markerCounts, setMarkerCounts] = useState<PersonalCounts | null>(null);
  const [markerError, setMarkerError] = useState<string | null>(null);
  const [bulkName, setBulkName] = useState("");
  // 049: rates typed after a `rates_missing` refusal; the same list goes with the import.
  const [typedRates, setTypedRates] = useState<Record<string, string>>({});
  const [manualRates, setManualRates] = useState<ManualRate[]>([]);

  const people = summary?.file.people ?? [];
  const peopleJson = JSON.stringify(peoplePayload(people, matches));
  const markersJson = JSON.stringify(markersPayload(markersOn, markers) ?? null);

  // Live counter of the Advanced step: the server matches the markers; nothing is decided here.
  useEffect(() => {
    setMarkerCounts(null);
    setMarkerError(null);
    if (step !== "advanced" || !file || !markersOn) return;
    let cancelled = false;
    const timer = window.setTimeout(async () => {
      try {
        const form = csvForm(file, {
          people: JSON.parse(peopleJson),
          dateOrder,
          markers: JSON.parse(markersJson) ?? undefined,
        });
        const res = await api<SplitwiseCsvPreview>("POST", `/groups/${group.id}/splitwise-csv/preview`, form);
        if (!cancelled) setMarkerCounts(res.counts.personal);
      } catch (e) {
        if (!cancelled) setMarkerError(errorText(e));
      }
    }, 400);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [step, file, markersOn, peopleJson, markersJson, dateOrder, group.id]);

  if (me && !me.profile) {
    return (
      <section className="px-5 pb-6">
        <p className="text-muted">Sign in with an account to import from Splitwise.</p>
      </section>
    );
  }

  const run = async <T,>(fn: () => Promise<T>): Promise<T | null> => {
    setBusy(true);
    setError(null);
    try {
      return await fn();
    } catch (e) {
      setError(errorText(e));
      return null;
    } finally {
      setBusy(false);
    }
  };

  const loadSummary = async (f: File, order: "dmy" | "mdy") => {
    const res = await run(() => api<SplitwiseCsvPreview>("POST", `/groups/${group.id}/splitwise-csv/preview`, csvForm(f, { dateOrder: order })));
    if (res) {
      setSummary(res);
      setMatches(initialMatches(res.file.people));
    }
  };

  const choosePersonal = async (choices: PersonalChoices) => {
    setPersonal(choices);
    await loadPreview(acceptDeleted, choices);
  };

  const onFile = async (f: File | undefined) => {
    if (!f) return;
    setFile(f);
    setPreview(null);
    setTypedRates({});
    setManualRates([]);
    setPersonal({});
    setMarkers({});
    setMarkersOn(false);
    setResult(null);
    setStep("upload");
    await loadSummary(f, dateOrder);
  };

  const body = (accept: boolean, choices: PersonalChoices = personal, other: boolean = acceptOther, rates: ManualRate[] = manualRates) =>
    csvForm(file as File, {
      acceptOtherRoute: other,
      people: peoplePayload(people, matches),
      dateOrder,
      acceptDeleted: accept,
      personal: choices,
      markers: markersPayload(markersOn, markers),
      manualRates: rates,
    });

  const loadPreview = async (accept = acceptDeleted, choices: PersonalChoices = personal, other: boolean = acceptOther, rates: ManualRate[] = manualRates) => {
    const res = await run(() => api<SplitwiseCsvPreview>("POST", `/groups/${group.id}/splitwise-csv/preview`, body(accept, choices, other, rates)));
    if (res) {
      setPreview(res);
      setStep("preview");
    }
  };

  const checkRates = () => {
    const rates = preview ? manualRatesFor(preview.rates_missing ?? [], typedRates, manualRates) : null;
    if (rates === null) return;
    setManualRates(rates);
    void loadPreview(acceptDeleted, personal, acceptOther, rates);
  };

  const doImport = async () => {
    const res = await run(() => api<SplitwiseCsvImportResult>("POST", `/groups/${group.id}/splitwise-csv/import`, body(acceptDeleted)));
    if (res) {
      setResult(res);
      setStep("done");
      await Promise.all([
        qc.invalidateQueries({ queryKey: ["expenses", group.id] }),
        qc.invalidateQueries({ queryKey: ["balances", group.id] }),
        qc.invalidateQueries({ queryKey: groupKey(String(group.id)) }),
      ]);
    }
  };

  const f = summary?.file;
  const showWhole = preview?.balances.some((b) => b.whole_group_cents !== null) ?? false;
  const needsAccept = preview?.refusal_code === "deleted_rows_not_accepted" || (acceptDeleted && (preview?.deleted_here.length ?? 0) > 0);
  const nothingNew = preview !== null && preview.refusal_code === null && preview.counts.expenses + preview.counts.payments === 0;

  return (
    <section className="space-y-4 px-5 pb-6">
      <div className="flex items-center justify-between gap-2">
        <h2 className="font-heading text-lg font-semibold">Import from Splitwise</h2>
        <Link to={`/g/${group.id}/settings`} className="min-h-11 content-center text-sm text-primary">
          Back
        </Link>
      </div>

      <Card className="space-y-2">
        <p className="text-sm text-muted">
          In Splitwise, open the group, then Settings → Export as spreadsheet. Upload that CSV here; uploading it again later adds only new rows.
        </p>
        <p className="text-sm text-muted" data-testid="splitwise-api-hint">
          Importing with your{" "}
          <Link to="/import/splitwise" className="text-primary">
            Splitwise API key
          </Link>{" "}
          keeps who paid for every row; the CSV loses it for personal expenses.
        </p>
        <label className="block space-y-1">
          <span className="text-sm font-medium">Splitwise export (CSV)</span>
          <input
            type="file"
            accept=".csv,text/csv"
            disabled={busy}
            className="block w-full text-sm"
            data-testid="splitwise-file"
            onChange={(e) => onFile(e.target.files?.[0])}
          />
        </label>
      </Card>

      {f && (
        <Card className="space-y-1" data-testid="splitwise-summary">
          <h3 className="font-semibold">In this file</h3>
          <p className="text-sm">
            {f.rows} rows{f.date_from ? `, ${f.date_from} to ${f.date_to}` : ""} · {f.currencies.join(", ")} · {f.people.length} people
          </p>
          <p className="text-sm text-muted">Dates read as {f.date_format}</p>
          {f.date_ambiguous && (
            <Button
              variant="ghost"
              disabled={busy}
              onClick={async () => {
                const next = dateOrder === "dmy" ? "mdy" : "dmy";
                setDateOrder(next);
                if (file) await loadSummary(file, next);
              }}
            >
              {dateOrder === "dmy" ? "Read as month first instead" : "Read as day first instead"}
            </Button>
          )}
          {step === "upload" && (
            <Button variant="primary" className="w-full" disabled={busy} onClick={() => setStep("match")}>
              Match people
            </Button>
          )}
        </Card>
      )}

      {f && step !== "upload" && step !== "done" && (
        <QueryState query={known} label="the people you can add">
          {(k) => (
        <Card className="space-y-3" data-testid="splitwise-match">
          <h3 className="font-semibold">Who is who</h3>
          {people.map((p) => (
            <label key={p.name} className="block space-y-1">
              <span className="flex flex-wrap items-baseline gap-x-2 text-sm font-medium break-words">
                {p.name}
                {isRememberedMatch(p, matches[p.name]) && (
                  <span className="text-xs font-normal text-muted" data-testid={`csv-remembered-${p.name}`}>
                    remembered from an earlier import
                  </span>
                )}
              </span>
              <select
                className="min-h-11 w-full rounded-md border border-line bg-card px-3"
                aria-label={`Match ${p.name}`}
                value={matchValue(matches[p.name])}
                onChange={(e) => {
                  setMatches((m) => ({
                    ...m,
                    [p.name]: choiceFromSelect(e.target.value),
                  }));
                  setPreview(null);
                  setPersonal({});
                  setMarkers({});
                  setStep("match");
                }}
              >
                <option value="">Choose…</option>
                {group.members.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.display_name}
                  </option>
                ))}
                {accountOptions(k.accounts, group.members).length > 0 && (
                  <optgroup label="Sharelo accounts">
                    {accountOptions(k.accounts, group.members).map((a) => (
                      <option key={a.profile_id} value={`p:${a.profile_id}`}>
                        {a.display_name} (account · {a.via_group})
                      </option>
                    ))}
                  </optgroup>
                )}
                <option value="new">Add as new person</option>
                {!p.has_amounts && <option value="ignore">Leave out</option>}
              </select>
            </label>
          ))}
          {step === "match" && (
            <Button variant="primary" className="w-full" disabled={busy || !canGoToPreview(people, matches)} onClick={() => setStep("advanced")}>
              Next
            </Button>
          )}
        </Card>
          )}
        </QueryState>
      )}

      {f && (step === "advanced" || step === "preview") && (
        <Card className="space-y-3" data-testid="splitwise-advanced">
          <h3 className="font-semibold">Advanced: description markers</h3>
          <p className="text-sm text-muted">
            Splitwise's export does not say who paid an expense they kept for themselves. If you marked those in the description (like "Kami- coffee" or "Coffee
            (K)"), type each person's marker and they are assigned automatically, the marker removed. Off by default.
          </p>
          <label className="flex min-h-11 items-center gap-3">
            <input
              type="checkbox"
              className="size-5"
              checked={markersOn}
              data-testid="splitwise-markers-on"
              onChange={(e) => {
                setMarkersOn(e.target.checked);
                setPreview(null);
                setStep("advanced");
              }}
            />
            <span>Use description markers</span>
          </label>
          {markersOn &&
            choosablePeople(people, matches).map((name) => {
              const m = markers[name] ?? { text: "", at: "start" as const };
              const set = (next: Partial<typeof m>) => {
                setMarkers((all) => ({ ...all, [name]: { ...m, ...next } }));
                setPreview(null);
                setStep("advanced");
              };
              return (
                <div key={name} className="space-y-1">
                  <span className="text-sm font-medium break-words">{name}</span>
                  <div className="flex gap-2">
                    <input
                      className="min-h-11 min-w-0 flex-1 rounded-md border border-line bg-card px-3"
                      aria-label={`Marker for ${name}`}
                      maxLength={50}
                      value={m.text}
                      onChange={(e) => set({ text: e.target.value })}
                    />
                    <select
                      className="min-h-11 rounded-md border border-line bg-card px-2"
                      aria-label={`Where ${name}'s marker sits`}
                      value={m.at}
                      onChange={(e) => set({ at: e.target.value as "start" | "end" })}
                    >
                      <option value="start">at the start</option>
                      <option value="end">at the end</option>
                    </select>
                  </div>
                </div>
              );
            })}
          {markersOn && (
            <p className="text-sm" aria-live="polite" data-testid="splitwise-marker-count">
              {markerError !== null
                ? `Could not count the matches: ${markerError}`
                : markerCounts === null
                  ? "Counting…"
                  : markerCounts.total === 0 // load-state: reached only after a successful count; failures show above
                    ? "No rows someone paid for themselves in this file"
                    : `Markers matched ${markerCounts.by_marker} of ${markerCounts.total} personal rows`}
            </p>
          )}
          {step === "advanced" && (
            <Button variant="primary" className="w-full" disabled={busy} onClick={() => loadPreview()}>
              Preview
            </Button>
          )}
        </Card>
      )}

      {preview && step === "preview" && (
        <Card className="space-y-3" data-testid="splitwise-preview">
          <h3 className="font-semibold">Preview</h3>
          <p className="text-sm" data-testid="splitwise-counts">
            {plural(preview.counts.expenses, "new expense")}, {plural(preview.counts.payments, "new payment")} · {preview.counts.skipped.existing} already
            imported · {preview.counts.skipped.no_effect + preview.counts.skipped.zero_cost + preview.counts.skipped.personal_skipped} skipped
            {preview.counts.adjusted ? ` · ${preview.counts.adjusted} with a 1-cent rounding fix` : ""}
            {preview.counts.foreign ? ` · ${preview.counts.foreign} converted from another currency` : ""}
          </p>
          {preview.counts.personal.total > 0 && (
            <p className="text-sm" data-testid="splitwise-personal-counts">
              {plural(preview.counts.personal.by_marker + preview.counts.personal.by_hand, "personal expense")} ({preview.counts.personal.by_marker} by marker,{" "}
              {preview.counts.personal.by_hand} chosen by hand) · {preview.counts.personal.skipped} skipped · {preview.counts.personal.unresolved} still to
              decide
            </p>
          )}
          {preview.personal_rows.length > 0 && (
            <div className="space-y-2" data-testid="splitwise-personal">
              <h3 className="font-semibold">
                {plural(preview.personal_rows.length, "expense")} someone paid for themselves — Splitwise's export doesn't say who
              </h3>
              <p className="text-sm text-muted">
                Choose who paid each one, or skip it. Balances do not change either way; a chosen row counts in that person's spending.
              </p>
              <div className="flex flex-wrap items-center gap-2">
                <select
                  className="min-h-11 rounded-md border border-line bg-card px-2"
                  aria-label="Assign all to"
                  value={bulkName}
                  onChange={(e) => setBulkName(e.target.value)}
                >
                  <option value="">Assign all to…</option>
                  {choosablePeople(people, matches).map((name) => (
                    <option key={name} value={name}>
                      {name}
                    </option>
                  ))}
                </select>
                <Button variant="ghost" disabled={busy || bulkName === ""} onClick={() => choosePersonal(chooseAll(preview.personal_rows, bulkName, personal))}>
                  Assign all
                </Button>
                <Button variant="ghost" disabled={busy} onClick={() => choosePersonal(chooseAll(preview.personal_rows, "skip", personal))}>
                  Skip these rows
                </Button>
              </div>
              <ul className="space-y-2">
                {preview.personal_rows.map((r) => (
                  <li key={r.line} className="space-y-1 rounded-md bg-sunken p-2 text-sm" data-testid={`splitwise-personal-${r.line}`}>
                    <div className="flex justify-between gap-2">
                      <span className="break-words">
                        {r.date} · {r.stored_description}
                      </span>
                      <span className="tabular-nums">
                        {formatMoney(r.amount_cents)} {r.currency}
                      </span>
                    </div>
                    {r.how === "marker" && <div className="text-muted">By marker · was "{r.description}"</div>}
                    {r.ambiguous.length > 0 && <div className="text-owe">Matches the markers of {r.ambiguous.join(" and ")}</div>}
                    <select
                      className="min-h-11 w-full rounded-md border border-line bg-card px-3"
                      aria-label={`Who paid ${r.description}`}
                      value={personalValue(r)}
                      disabled={busy}
                      onChange={(e) => {
                        const next = { ...personal };
                        if (e.target.value === "") delete next[String(r.line)];
                        else next[String(r.line)] = e.target.value;
                        void choosePersonal(next);
                      }}
                    >
                      <option value="">Choose…</option>
                      {choosablePeople(people, matches).map((name) => (
                        <option key={name} value={name}>
                          {name}
                        </option>
                      ))}
                      <option value="skip">Skip</option>
                    </select>
                  </li>
                ))}
              </ul>
            </div>
          )}
          <div className="overflow-x-auto">
            <table className="w-full text-sm" data-testid="splitwise-balances">
              <thead>
                <tr className="text-left text-muted">
                  <th className="py-1 pr-2 font-medium">Person</th>
                  <th className="py-1 pr-2 font-medium">Splitwise</th>
                  <th className="py-1 pr-2 font-medium">After import</th>
                  {showWhole && <th className="py-1 pr-2 font-medium">Whole group</th>}
                  <th className="py-1 font-medium">Check</th>
                </tr>
              </thead>
              <tbody>
                {preview.balances.map((b) => (
                  <tr key={`${b.currency}-${b.name}`} className="border-t border-line align-top">
                    <td className="py-1 pr-2 break-words">{b.name}</td>
                    <td className="py-1 pr-2 tabular-nums">
                      {signed(b.file_cents)} {b.currency}
                    </td>
                    <td className="py-1 pr-2 tabular-nums">{signed(b.ours_cents)}</td>
                    {showWhole && <td className="py-1 pr-2 tabular-nums">{b.whole_group_cents === null ? "" : signed(b.whole_group_cents)}</td>}
                    <td className="py-1">
                      <StatusCell b={b} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {showWhole && <p className="text-xs text-muted">"After import" counts only rows from Splitwise; "Whole group" also includes expenses added here.</p>}
          <HeldList title="Imported earlier but not in this file" rows={preview.only_ours} testid="splitwise-only-ours" />
          <HeldList title="In this file but deleted here" rows={preview.deleted_here} testid="splitwise-deleted-here" />
          {needsAccept && (
            <label className="flex min-h-11 items-center gap-3">
              <input
                type="checkbox"
                className="size-5"
                checked={acceptDeleted}
                onChange={async (e) => {
                  setAcceptDeleted(e.target.checked);
                  await loadPreview(e.target.checked);
                }}
              />
              <span>I deleted these on purpose</span>
            </label>
          )}
          {preview.other_route_present && (
            <label className="flex items-start gap-3" data-testid="splitwise-other-route">
              <input
                type="checkbox"
                className="mt-1 size-5"
                checked={acceptOther}
                onChange={async (e) => {
                  setAcceptOther(e.target.checked);
                  await loadPreview(acceptDeleted, personal, e.target.checked);
                }}
              />
              <span className="text-sm">
                This group already holds this Splitwise history imported with an API key. Importing the CSV too counts every expense twice.
                Import anyway.
              </span>
            </label>
          )}
          {preview.errors.length > 0 && (
            <ul className="space-y-1 text-sm text-danger" data-testid="splitwise-errors">
              {preview.errors.map((e, i) => (
                <li key={i} className="break-words">
                  Line {e.line}: {e.detail || e.code}
                </li>
              ))}
            </ul>
          )}
          {preview.refusal &&
            preview.refusal_code !== "deleted_rows_not_accepted" &&
            preview.refusal_code !== "personal_rows_unresolved" &&
            preview.refusal_code !== "splitwise_api_import_present" && (
            <p role="alert" className="break-words text-sm text-danger" data-testid="splitwise-refusal">
              {preview.refusal}
            </p>
          )}
          {preview.refusal_code === "rates_missing" && (
            <RatePrompt
              missing={preview.rates_missing ?? []}
              typed={typedRates}
              onType={(currency, text) => setTypedRates((prev) => ({ ...prev, [currency]: text }))}
              onCheck={checkRates}
              busy={busy}
            />
          )}
          <HomeRatesNote missing={preview.home_rates_missing ?? []} />
          {nothingNew && <p data-testid="splitwise-nothing-new">0 new rows: nothing new in this file.</p>}
          <ul className="space-y-2" data-testid="splitwise-rows">
            {preview.rows.map((r) => (
              <li key={r.line} className="rounded-md bg-sunken p-2 text-sm">
                <div className="flex justify-between gap-2">
                  <span className="break-words">
                    {r.date} · {r.description}
                  </span>
                  <span className="tabular-nums">{r.kind === "skipped" ? "" : formatMoney(r.amount_cents)}</span>
                </div>
                <div className="text-muted">
                  {r.status === "unassigned"
                    ? "Paid for themselves: choose who above"
                    : r.status === "personal_skipped"
                      ? "Skipped by you"
                      : r.kind === "skipped" && r.flags.includes("personal")
                        ? "Paid for themselves"
                        : r.kind === "skipped"
                          ? "Skipped: no effect on anyone"
                          : r.kind === "payment"
                            ? `Payment ${r.payers[0]?.name} → ${r.splits[0]?.name}`
                            : `${r.category} · ${r.flags.includes("personal") ? "personal, " : ""}paid by ${r.payers.map((p) => p.name).join(", ")}`}
                  {r.status === "existing" ? " · already imported" : ""}
                  {r.flags.includes("foreign") ? ` · converted from ${r.original_currency}` : ""}
                  {r.flags.includes("adjusted") ? " · 1-cent rounding fix" : ""}
                  {r.flags.includes("unknown_category") ? " · category not found, filed under General" : ""}
                </div>
              </li>
            ))}
          </ul>
          <Button variant="primary" className="w-full" disabled={busy || !preview.can_import} onClick={doImport}>
            Import
          </Button>
        </Card>
      )}

      {result && step === "done" && (
        <Card variant="soft" className="space-y-2" data-testid="splitwise-result">
          <p>{importLine(result)}</p>
          {result.members_created.length > 0 && <p className="text-sm">Added: {result.members_created.map((m) => m.display_name).join(", ")}</p>}
          {result.accounts_added.length > 0 && (
            <p className="text-sm">Added with their account: {result.accounts_added.map((m) => m.display_name).join(", ")}</p>
          )}
          <Link to={`/g/${group.id}/expenses`} className="inline-flex min-h-11 items-center font-medium text-primary">
            See expenses
          </Link>
        </Card>
      )}

      {error && <ErrorText>{error}</ErrorText>}
    </section>
  );
}
