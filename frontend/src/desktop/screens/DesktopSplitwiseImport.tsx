// Desktop Splitwise CSV import (053 §4): the phone page's steps on a wide screen. State and every
// request come from `pages/useSplitwiseCsvImport.ts`, the phone page's hook, so both send the same form.
import { Link, useOutletContext } from "react-router-dom";

import type { GroupDetail } from "../../api";
import { HomeRatesNote, RatePrompt } from "../../components/RatePrompt";
import { Button, ErrorText, INPUT, QueryState } from "../../components/ui";
import { formatMoney } from "../../lib/money";
import { accountOptions } from "../../lib/splitwiseApi";
import { canGoToPreview, choiceFromSelect, chooseAll, choosablePeople, importLine, isRememberedMatch, matchValue, personalValue } from "../../lib/splitwiseImport";
import { HeldList, plural, signed, StatusCell } from "../../pages/SplitwiseImport";
import { useSplitwiseCsvImport } from "../../pages/useSplitwiseCsvImport";
import { PanelBody, PreviewLayout, PreviewTable } from "./SplitwisePreviewTable";
import { importPath } from "../../lib/importRoute";

const SECTION = "space-y-3 rounded-card border border-line bg-card p-5";
const TH = "h-(--table-row-height) px-3 text-left font-semibold text-muted";

/** 058: rendered by the Import page with the chosen `group`; the old group route redirects there. */
export default function DesktopSplitwiseImport({ group: chosen }: { group?: GroupDetail } = {}) {
  const outlet = useOutletContext<GroupDetail | undefined>();
  const group = (chosen ?? outlet) as GroupDetail;
  const s = useSplitwiseCsvImport(group);
  const { me, known, step, setStep, preview, matches, dateOrder, busy, error, people, f } = s;

  if (me && !me.profile) {
    return <p className="text-muted">Sign in with an account to import from Splitwise.</p>;
  }

  return (
    // 058: rendered inside the Import page, whose `data-desktop-screen="import"` is the marker.
    <section className="space-y-6" data-testid="sw-desktop-csv">
      <div className="flex items-center justify-between gap-4">
        <h1 className="font-heading text-xl font-semibold">Import from Splitwise (CSV)</h1>
        <Link to="/import" className="text-sm text-primary">
          Back to Import
        </Link>
      </div>

      <div className="grid grid-cols-2 items-start gap-6">
        <div className={SECTION}>
          <p className="text-sm text-muted">
            In Splitwise, open the group, then Settings → Export as spreadsheet. Upload that CSV here; uploading it again later adds only new rows.
          </p>
          <p className="text-sm text-muted">
            Importing with your{" "}
            <Link to={importPath("splitwise-api", group.id)} className="text-primary">
              Splitwise API key
            </Link>{" "}
            keeps who paid for every row; the CSV loses it for personal expenses.
          </p>
          <label className="block space-y-1">
            <span className="text-sm font-medium">Splitwise export (CSV)</span>
            <input type="file" accept=".csv,text/csv" disabled={busy} className="block w-full text-sm" data-testid="splitwise-file" onChange={(e) => s.onFile(e.target.files?.[0])} />
          </label>
        </div>
        {f && (
          <div className={SECTION} data-testid="splitwise-summary">
            <h2 className="font-semibold">In this file</h2>
            <p className="text-sm">
              {f.rows} rows{f.date_from ? `, ${f.date_from} to ${f.date_to}` : ""} · {f.currencies.join(", ")} · {f.people.length} people
            </p>
            <p className="text-sm text-muted">Dates read as {f.date_format}</p>
            <div className="flex gap-2">
              {f.date_ambiguous && (
                <Button variant="ghost" disabled={busy} onClick={() => void s.switchDateOrder()}>
                  {dateOrder === "dmy" ? "Read as month first instead" : "Read as day first instead"}
                </Button>
              )}
              {step === "upload" && (
                <Button variant="primary" disabled={busy} onClick={() => setStep("match")}>
                  Match people
                </Button>
              )}
            </div>
          </div>
        )}
      </div>

      {f && step !== "upload" && step !== "done" && (
        <div className="grid grid-cols-2 items-start gap-6">
          <QueryState query={known} label="the people you can add">
            {(k) => (
              <div className={SECTION} data-testid="splitwise-match">
                <h2 className="font-semibold">Who is who</h2>
                <table className="w-full border-collapse text-sm" aria-label="Who is who">
                  <thead>
                    <tr className="border-b border-line">
                      <th scope="col" className={TH}>
                        Splitwise person
                      </th>
                      <th scope="col" className={TH}>
                        In this group
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {people.map((p) => (
                      <tr key={p.name} className="border-b border-line-subtle last:border-b-0">
                        <td className="px-3 py-2 align-middle">
                          <span className="font-medium break-words">{p.name}</span>
                          <span className="block text-xs text-muted">
                            {p.has_amounts ? "has amounts in this file" : "no amounts in this file"}
                            {isRememberedMatch(p, matches[p.name]) && <span data-testid={`csv-remembered-${p.name}`}> · remembered from an earlier import</span>}
                          </span>
                        </td>
                        <td className="px-3 py-2 align-middle">
                          <select className={INPUT} aria-label={`Match ${p.name}`} value={matchValue(matches[p.name])} onChange={(e) => s.setMatch(p.name, choiceFromSelect(e.target.value))}>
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
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                {step === "match" && (
                  <Button variant="primary" disabled={busy || !canGoToPreview(people, matches)} onClick={() => setStep("advanced")}>
                    Next
                  </Button>
                )}
              </div>
            )}
          </QueryState>

          {(step === "advanced" || step === "preview") && <Markers s={s} />}
        </div>
      )}

      {preview && step === "preview" && (
        <>
          {preview.personal_rows.length > 0 && <PersonalRows s={s} />}
          <PreviewLayout
            table={<PreviewTable rows={preview.table} groupCurrency={group.currency} />}
            panel={
              <PanelBody actions={<Actions s={s} />}>
                <h2 className="font-semibold">Balance check</h2>
                <p className="text-sm" data-testid="splitwise-counts">
                  {plural(preview.counts.expenses, "new expense")}, {plural(preview.counts.payments, "new payment")} · {preview.counts.skipped.existing} already imported ·{" "}
                  {preview.counts.skipped.no_effect + preview.counts.skipped.zero_cost + preview.counts.skipped.personal_skipped} skipped
                  {preview.counts.adjusted ? ` · ${preview.counts.adjusted} with a 1-cent rounding fix` : ""}
                  {preview.counts.foreign ? ` · ${preview.counts.foreign} converted from another currency` : ""}
                </p>
                <table className="w-full border-collapse text-sm" data-testid="splitwise-balances">
                  <thead>
                    <tr className="border-b border-line text-left text-muted">
                      <th className="py-1 pr-2 font-medium">Person</th>
                      <th className="py-1 pr-2 text-right font-medium">Splitwise</th>
                      <th className="py-1 pr-2 text-right font-medium">Import</th>
                      {s.showWhole && <th className="py-1 pr-2 text-right font-medium">Whole group</th>}
                      <th className="py-1 font-medium">Check</th>
                    </tr>
                  </thead>
                  <tbody>
                    {preview.balances.map((b) => (
                      <tr key={`${b.currency}-${b.name}`} className="border-b border-line-subtle align-top last:border-b-0">
                        <td className="py-1 pr-2 break-words">{b.name}</td>
                        <td className="py-1 pr-2 text-right tabular-nums">
                          {signed(b.file_cents)} {b.currency}
                        </td>
                        <td className="py-1 pr-2 text-right tabular-nums">{signed(b.ours_cents)}</td>
                        {s.showWhole && <td className="py-1 pr-2 text-right tabular-nums">{b.whole_group_cents === null ? "" : signed(b.whole_group_cents)}</td>}
                        <td className="py-1">
                          <StatusCell b={b} />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                {s.showWhole && <p className="text-xs text-muted">"Import" counts only rows from Splitwise; "Whole group" also includes expenses added here.</p>}
                <HeldList title="Imported earlier but not in this file" rows={preview.only_ours} testid="splitwise-only-ours" />
                <HeldList title="In this file but deleted here" rows={preview.deleted_here} testid="splitwise-deleted-here" />
              </PanelBody>
            }
          />
        </>
      )}

      {s.result && step === "done" && (
        <div className={SECTION} data-testid="splitwise-result">
          <p>{importLine(s.result)}</p>
          {s.result.members_created.length > 0 && <p className="text-sm">Added: {s.result.members_created.map((m) => m.display_name).join(", ")}</p>}
          {s.result.accounts_added.length > 0 && <p className="text-sm">Added with their account: {s.result.accounts_added.map((m) => m.display_name).join(", ")}</p>}
          <Link to={`/g/${group.id}/expenses`} className="font-medium text-primary">
            See expenses
          </Link>
        </div>
      )}

      {error && <ErrorText>{error}</ErrorText>}
    </section>
  );
}

type S = ReturnType<typeof useSplitwiseCsvImport>;

function Markers({ s }: { s: S }) {
  const { markersOn, setMarkersOn, markers, setMarkers, setPreview, setStep, people, matches, markerCounts, markerError, step, busy } = s;
  return (
    <div className={SECTION} data-testid="splitwise-advanced">
      <h2 className="font-semibold">Advanced: description markers</h2>
      <p className="text-sm text-muted">
        Splitwise's export does not say who paid an expense they kept for themselves. If you marked those in the description (like "Kami- coffee" or "Coffee (K)"),
        type each person's marker and they are assigned automatically, the marker removed. Off by default.
      </p>
      <label className="flex items-center gap-3">
        <input
          type="checkbox"
          className="size-4"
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
            <div key={name} className="grid grid-cols-[minmax(0,1fr)_minmax(0,2fr)_auto] items-center gap-2">
              <span className="text-sm font-medium break-words">{name}</span>
              <input className={INPUT} aria-label={`Marker for ${name}`} maxLength={50} value={m.text} onChange={(e) => set({ text: e.target.value })} />
              <select className={INPUT} aria-label={`Where ${name}'s marker sits`} value={m.at} onChange={(e) => set({ at: e.target.value as "start" | "end" })}>
                <option value="start">at the start</option>
                <option value="end">at the end</option>
              </select>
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
        <Button variant="primary" disabled={busy} onClick={() => void s.loadPreview()}>
          Preview
        </Button>
      )}
    </div>
  );
}

function PersonalRows({ s }: { s: S }) {
  const { preview, people, matches, personal, bulkName, setBulkName, busy } = s;
  if (!preview) return null; // load-state: rendered only under a finished preview
  const names = choosablePeople(people, matches);
  return (
    <div className={SECTION} data-testid="splitwise-personal">
      <h2 className="font-semibold">{plural(preview.personal_rows.length, "expense")} someone paid for themselves — Splitwise's export doesn't say who</h2>
      <p className="text-sm text-muted">Choose who paid each one, or skip it. Balances do not change either way; a chosen row counts in that person's spending.</p>
      <div className="flex flex-wrap items-center gap-2">
        <select className={`${INPUT} w-auto`} aria-label="Assign all to" value={bulkName} onChange={(e) => setBulkName(e.target.value)}>
          <option value="">Assign all to…</option>
          {names.map((name) => (
            <option key={name} value={name}>
              {name}
            </option>
          ))}
        </select>
        <Button variant="ghost" disabled={busy || bulkName === ""} onClick={() => void s.choosePersonal(chooseAll(preview.personal_rows, bulkName, personal))}>
          Assign all
        </Button>
        <Button variant="ghost" disabled={busy} onClick={() => void s.choosePersonal(chooseAll(preview.personal_rows, "skip", personal))}>
          Skip these rows
        </Button>
      </div>
      <table className="w-full border-collapse text-sm" aria-label="Paid for themselves">
        <thead>
          <tr className="border-b border-line">
            <th className={TH}>Date</th>
            <th className={TH}>Description</th>
            <th className={`${TH} text-right`}>Amount</th>
            <th className={TH}>Who paid</th>
          </tr>
        </thead>
        <tbody>
          {preview.personal_rows.map((r) => (
            <tr key={r.line} className="border-b border-line-subtle last:border-b-0" data-testid={`splitwise-personal-${r.line}`}>
              <td className="px-3 py-1">{r.date}</td>
              <td className="px-3 py-1 break-words">
                {r.stored_description}
                {r.how === "marker" && <span className="block text-xs text-muted">By marker · was "{r.description}"</span>}
                {r.ambiguous.length > 0 && <span className="block text-xs text-owe">Matches the markers of {r.ambiguous.join(" and ")}</span>}
              </td>
              <td className="px-3 py-1 text-right tabular-nums">
                {formatMoney(r.amount_cents)} {r.currency}
              </td>
              <td className="px-3 py-1">
                <select
                  className={INPUT}
                  aria-label={`Who paid ${r.description}`}
                  value={personalValue(r)}
                  disabled={busy}
                  onChange={(e) => {
                    const next = { ...personal };
                    if (e.target.value === "") delete next[String(r.line)];
                    else next[String(r.line)] = e.target.value;
                    void s.choosePersonal(next);
                  }}
                >
                  <option value="">Choose…</option>
                  {names.map((name) => (
                    <option key={name} value={name}>
                      {name}
                    </option>
                  ))}
                  <option value="skip">Skip</option>
                </select>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Actions({ s }: { s: S }) {
  const { preview, busy, acceptDeleted, setAcceptDeleted, acceptOther, setAcceptOther, typedRates, setTypedRates, personal } = s;
  if (!preview) return null; // load-state: rendered only under a finished preview
  return (
    <>
      {s.needsAccept && (
        <label className="flex items-center gap-3 text-sm">
          <input
            type="checkbox"
            className="size-4"
            checked={acceptDeleted}
            onChange={async (e) => {
              setAcceptDeleted(e.target.checked);
              await s.loadPreview(e.target.checked);
            }}
          />
          <span>I deleted these on purpose</span>
        </label>
      )}
      {preview.other_route_present && (
        <label className="flex items-start gap-3 text-sm" data-testid="splitwise-other-route">
          <input
            type="checkbox"
            className="mt-1 size-4"
            checked={acceptOther}
            onChange={async (e) => {
              setAcceptOther(e.target.checked);
              await s.loadPreview(acceptDeleted, personal, e.target.checked);
            }}
          />
          <span>This group already holds this Splitwise history imported with an API key. Importing the CSV too counts every expense twice. Import anyway.</span>
        </label>
      )}
      {preview.errors.length > 0 && (
        <ul className="max-h-40 space-y-1 overflow-y-auto text-sm text-danger" data-testid="splitwise-errors">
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
          onCheck={s.checkRates}
          busy={busy}
        />
      )}
      <HomeRatesNote missing={preview.home_rates_missing ?? []} />
      {s.nothingNew && <p data-testid="splitwise-nothing-new">0 new rows: nothing new in this file.</p>}
      <Button variant="primary" className="w-full" disabled={busy || !preview.can_import} onClick={() => void s.doImport()}>
        Import
      </Button>
    </>
  );
}
