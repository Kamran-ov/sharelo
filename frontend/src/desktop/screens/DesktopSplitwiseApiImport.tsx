// Desktop Splitwise API import (053 §4): the phone page's steps on a wide screen. State, the key
// (ADR 013: hook state only) and every request come from `pages/useSplitwiseApiImport.ts`, the
// phone page's hook, so both send the same bodies.
import { Link } from "react-router-dom";

import { HomeRatesNote, RatePrompt } from "../../components/RatePrompt";
import { Button, ErrorText, INPUT, LoadFailure, QueryState } from "../../components/ui";
import { accountOptions, balanceNumbers, canStart, choiceValue, dateRange, explainLines, fromSelect, isRemembered } from "../../lib/splitwiseApi";
import { BalanceStatus, plural } from "../../pages/SplitwiseApiImport";
import { useSplitwiseApiImport } from "../../pages/useSplitwiseApiImport";
import { PanelBody, PreviewLayout, PreviewTable } from "./SplitwisePreviewTable";

const SECTION = "space-y-3 rounded-card border border-line bg-card p-5";
const TH = "h-(--table-row-height) px-3 text-left font-semibold text-muted";
const TD = "px-3 py-2 align-top";

type S = ReturnType<typeof useSplitwiseApiImport>;

export default function DesktopSplitwiseApiImport() {
  const s = useSplitwiseApiImport();
  const { me, step, busy, error, apiKey, setApiKey } = s;

  if (me && !me.profile) {
    return <p className="text-muted">Sign in with an account to import from Splitwise.</p>;
  }

  return (
    // 058: rendered inside the Import page, whose `data-desktop-screen="import"` is the marker.
    <section className="space-y-6" data-testid="sw-api-page">
      <div className="flex items-center justify-between gap-4">
        <h1 className="font-heading text-xl font-semibold">Import from Splitwise</h1>
        <Link to="/groups" className="text-sm text-primary">
          Back
        </Link>
      </div>

      {step === "connect" && (
        <div className={`${SECTION} max-w-(--panel-width)`} data-testid="sw-connect">
          <p className="text-sm text-muted">
            Get your API key at secure.splitwise.com/apps → Register your application → API key. Sharelo uses it only while this page is open; it is never stored.
          </p>
          <label className="block space-y-1">
            <span className="text-sm font-medium">Splitwise API key</span>
            <input type="password" autoComplete="off" spellCheck={false} className={INPUT} value={apiKey} data-testid="sw-key" onChange={(e) => setApiKey(e.target.value)} />
          </label>
          <Button variant="primary" disabled={busy || !apiKey.trim()} data-testid="sw-fetch" onClick={() => void s.connect()}>
            {busy ? "Fetching…" : "Fetch my groups"}
          </Button>
          {error && <ErrorText>{error}</ErrorText>}
        </div>
      )}

      {step === "choose" && s.list && <Choose s={s} />}
      {step === "group" && s.current && s.target && <GroupStep s={s} />}
      {step === "summary" && <Summary s={s} />}
    </section>
  );
}

function Choose({ s }: { s: S }) {
  const { swGroups, stats, ticked, targets, myGroups, homeId, busy, error } = s;
  return (
    <div className="space-y-3" data-testid="sw-choose">
      <p className="text-sm text-muted">Tick the groups to bring over. Each one is checked against Splitwise's balances before it is imported.</p>
      {myGroups.isError && <LoadFailure label="your groups" error={myGroups.error} retrying={myGroups.isFetching} onRetry={() => void myGroups.refetch()} />}
      <div className="overflow-x-auto rounded-card border border-line bg-card">
        <table className="w-full border-collapse text-sm" aria-label="Splitwise groups">
          <thead>
            <tr className="border-b border-line">
              <th scope="col" className={`${TH} w-10`}>
                <span className="sr-only">Import</span>
              </th>
              <th scope="col" className={TH}>
                Splitwise group
              </th>
              <th scope="col" className={TH}>
                Contents
              </th>
              <th scope="col" className={TH}>
                Import into
              </th>
            </tr>
          </thead>
          <tbody>
            {swGroups.length === 0 && ( // load-state: `list` is a finished request's answer, not a query
              <tr>
                <td colSpan={4} className="px-3 py-6 text-center text-muted">
                  Your Splitwise account has no groups.
                </td>
              </tr>
            )}
            {swGroups.map((g) => {
              const st = stats[g.id];
              const on = ticked.includes(g.id);
              const t = targets[g.id];
              return (
                <tr key={g.id} className="border-b border-line-subtle last:border-b-0" data-testid={`sw-card-${g.id}`}>
                  <td className={TD}>
                    <input type="checkbox" className="mt-1 size-4" aria-label={`Import ${g.name}`} checked={on} data-testid={`sw-tick-${g.id}`} onChange={() => s.toggle(g)} />
                  </td>
                  <td className={TD}>
                    <span className="font-semibold break-words">{g.name}</span>
                    <span className="block text-muted">{g.members.map((m) => m.name).join(", ")}</span>
                    {g.imported_into.map((i) => (
                      <span key={i.group_id} className="block text-owe">
                        Imported before into {i.name}
                      </span>
                    ))}
                    {g.imported_elsewhere && <span className="block text-owe">Imported before by someone else</span>}
                  </td>
                  <td className={TD} aria-live="polite" data-testid={`sw-stats-${g.id}`}>
                    {(!st || st.state === "loading") && <span className="text-muted">Loading…</span>}
                    {st?.state === "ok" && (
                      <span>
                        {plural(st.stats.expenses, "expense")} · {plural(st.stats.payments, "payment")} · {dateRange(st.stats)} ·{" "}
                        {Object.keys(st.stats.currencies).join(", ") || st.stats.suggested_currency}
                      </span>
                    )}
                    {st?.state === "error" && (
                      <span className="flex items-center gap-2">
                        <ErrorText>{st.text}</ErrorText>
                        <Button variant="ghost" onClick={() => s.retryStats(g.id)}>
                          Retry
                        </Button>
                      </span>
                    )}
                  </td>
                  <td className={TD}>
                    {on && t && (
                      <div className="space-y-2">
                        <div className="flex gap-4">
                          <label className="flex items-center gap-2">
                            <input
                              type="radio"
                              name={`target-${g.id}`}
                              checked={t.kind === "new"}
                              data-testid={`sw-target-new-${g.id}`}
                              onChange={() => s.setTargetOf(g.id, { kind: "new", name: g.name, currency: st?.state === "ok" ? st.stats.suggested_currency : "EUR" })}
                            />
                            New Sharelo group
                          </label>
                          <label className="flex items-center gap-2">
                            <input
                              type="radio"
                              name={`target-${g.id}`}
                              checked={t.kind === "existing"}
                              data-testid={`sw-target-existing-${g.id}`}
                              onChange={() => s.setTargetOf(g.id, { kind: "existing", groupId: null })}
                            />
                            Into an existing group
                          </label>
                        </div>
                        {t.kind === "new" && (
                          <div className="grid grid-cols-[minmax(0,1fr)_6rem] gap-2">
                            <input className={INPUT} aria-label="New group name" value={t.name} maxLength={100} onChange={(e) => s.setTargetOf(g.id, { ...t, name: e.target.value })} />
                            <input
                              className={INPUT}
                              aria-label="Currency"
                              value={t.currency}
                              maxLength={3}
                              data-testid={`sw-currency-${g.id}`}
                              onChange={(e) => s.setTargetOf(g.id, { ...t, currency: e.target.value.toUpperCase() })}
                            />
                            <span className="col-span-2 text-muted">{homeId === null ? "A group of its own." : "Linked to your Home."}</span>
                          </div>
                        )}
                        {t.kind === "existing" && (
                          <select
                            className={INPUT}
                            aria-label="Existing group"
                            data-testid={`sw-existing-${g.id}`}
                            value={t.groupId === null ? "" : String(t.groupId)}
                            onChange={(e) => s.setTargetOf(g.id, { kind: "existing", groupId: e.target.value ? Number(e.target.value) : null })}
                          >
                            <option value="">Choose a group…</option>
                            {(myGroups.data ?? []).map((mg) => (
                              <option key={mg.id} value={mg.id}>
                                {mg.name} ({mg.currency})
                              </option>
                            ))}
                          </select>
                        )}
                      </div>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <Button variant="primary" disabled={busy || !canStart(ticked, targets)} data-testid="sw-start" onClick={() => void s.start()}>
        Start importing ({ticked.length})
      </Button>
      {error && <ErrorText>{error}</ErrorText>}
    </div>
  );
}

function GroupStep({ s }: { s: S }) {
  const { current, target, index, queue, myGroups, result, preview, lostAnswer, error, busy } = s;
  if (!current || !target) return null; // load-state: the caller renders this only with both set
  const targetName = target.kind === "new" ? `new group “${target.name}”` : ((myGroups.data ?? []).find((g) => g.id === target.groupId)?.name ?? "existing group");
  const groupCurrency = preview?.target.currency ?? (target.kind === "new" ? target.currency : ((myGroups.data ?? []).find((g) => g.id === target.groupId)?.currency ?? ""));
  return (
    <div className="space-y-4" data-testid="sw-group">
      <div className="flex items-baseline justify-between gap-4">
        <h2 className="font-heading text-lg font-semibold break-words">
          {current.name} → {targetName}
        </h2>
        <span className="text-sm text-muted">
          Group {index + 1} of {queue.length}
        </span>
      </div>

      {!result && <Match s={s} />}

      {lostAnswer && (
        <div className={SECTION} data-testid="sw-lost-answer">
          <p className="text-sm">{error}</p>
          <Button variant="primary" disabled={busy} onClick={() => void s.runPreview()}>
            Preview again
          </Button>
        </div>
      )}

      {preview && !result && (
        <PreviewLayout
          table={<PreviewTable rows={preview.table} groupCurrency={groupCurrency} />}
          panel={
            <PanelBody actions={<Actions s={s} />}>
              <h3 className="font-semibold">Balance check</h3>
              <ul className="space-y-0.5 text-sm" data-testid="sw-counts">
                <li>{plural(preview.counts.expenses, "shared expense")}</li>
                <li>{plural(preview.counts.personal, "personal expense")}</li>
                <li>{plural(preview.counts.payments, "payment")}</li>
                {preview.counts.foreign > 0 && <li>{plural(preview.counts.foreign, "row")} in another currency, converted at ECB rates</li>}
                {preview.counts.existing > 0 && <li>{preview.counts.existing} already imported, skipped</li>}
                {preview.counts.deleted_skipped > 0 && <li>{preview.counts.deleted_skipped} deleted in Splitwise, skipped</li>}
                {preview.counts.zero_cost_skipped > 0 && <li>{preview.counts.zero_cost_skipped} with no amount, skipped</li>}
                {preview.counts.unknown_categories > 0 && (
                  <li>
                    {preview.counts.unknown_categories} with a category we do not have ({preview.unknown_category_names.join(", ")}), put under Uncategorized › General
                  </li>
                )}
              </ul>
              {preview.nothing_new && <p className="text-sm font-medium">Nothing new to import.</p>}
              {preview.balances.length > 0 && (
                <table className="w-full border-collapse text-sm" data-testid="sw-balances">
                  <thead>
                    <tr className="border-b border-line text-left text-muted">
                      <th className="py-1 pr-2 font-medium">Person</th>
                      <th className="py-1 pr-2 font-medium">Splitwise / import</th>
                      <th className="py-1 font-medium">Check</th>
                    </tr>
                  </thead>
                  <tbody>
                    {preview.balances.map((b) => (
                      <tr key={`${b.currency}-${b.name}`} className="border-b border-line-subtle align-top last:border-b-0">
                        <td className="py-1 pr-2 break-words font-medium">{b.name}</td>
                        <td className="py-1 pr-2">
                          <span className="tabular-nums" data-testid="sw-balance-numbers">
                            {balanceNumbers(b)}
                          </span>
                          {b.explain && (
                            <div className="mt-1 space-y-0.5" data-testid={`sw-why-${b.currency}-${b.name}`}>
                              <p className="font-medium">Why it differs</p>
                              <ul className="space-y-0.5 text-muted">
                                {explainLines(b).map((l) => (
                                  <li key={l.key} className={`break-words${l.kind === "conversion" ? " pl-3" : ""}`}>
                                    {l.text}
                                  </li>
                                ))}
                              </ul>
                            </div>
                          )}
                        </td>
                        <td className="py-1">
                          <BalanceStatus b={b} />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </PanelBody>
          }
        />
      )}

      {error && !lostAnswer && <ErrorText>{error}</ErrorText>}

      {result && (
        <div className={SECTION} data-testid="sw-result">
          <p className="font-medium">
            Imported {plural(result.created_expenses, "expense")} and {plural(result.created_payments, "payment")} into {result.group_name}.
          </p>
          {result.accounts_added.length > 0 && (
            <p className="text-sm" data-testid="sw-accounts-added">
              Added with their account: {result.accounts_added.map((m) => m.display_name).join(", ")}
            </p>
          )}
          <Button variant="primary" data-testid="sw-next" onClick={() => void s.next()}>
            {index + 1 < queue.length ? "Next group" : "Finish"}
          </Button>
        </div>
      )}
      {!result && (
        <Button variant="ghost" disabled={busy} data-testid="sw-skip" onClick={() => void s.skip()}>
          Skip this group
        </Button>
      )}
    </div>
  );
}

function Match({ s }: { s: S }) {
  const { peopleQuery, persons, people, setPeople, setPreview, members, myMemberId, matchedFor, currentId, busy, preview } = s;
  return (
    <QueryState query={peopleQuery} label="your earlier matches">
      {(known) => (
        <div className={`${SECTION} max-w-(--content-max)`} data-testid="sw-match">
          <h3 className="font-semibold">Match people</h3>
          <table className="w-full border-collapse text-sm" aria-label="Match people">
            <thead>
              <tr className="border-b border-line">
                <th scope="col" className={TH}>
                  Splitwise person
                </th>
                <th scope="col" className={TH}>
                  In Sharelo
                </th>
              </tr>
            </thead>
            <tbody>
              {persons.map((p) => (
                <tr key={p.sw_user_id} className="border-b border-line-subtle last:border-b-0">
                  <td className="px-3 py-2 align-middle">
                    <span className="font-medium break-words">{p.name}</span>
                    <span className="block text-xs text-muted">
                      {p.has_amounts ? "has amounts in this group" : "no amounts in this group"}
                      {isRemembered(p.sw_user_id, people[String(p.sw_user_id)], known.remembered) && (
                        <span data-testid={`sw-remembered-${p.sw_user_id}`}> · remembered from an earlier import</span>
                      )}
                    </span>
                  </td>
                  <td className="px-3 py-2 align-middle">
                    <select
                      className={INPUT}
                      aria-label={`Match ${p.name}`}
                      data-testid={`sw-person-${p.sw_user_id}`}
                      value={choiceValue(people[String(p.sw_user_id)])}
                      onChange={(e) => {
                        setPeople((prev) => ({ ...prev, [String(p.sw_user_id)]: fromSelect(e.target.value) }));
                        setPreview(null);
                      }}
                    >
                      <option value="me">Me</option>
                      {members
                        .filter((m) => m.id !== myMemberId)
                        .map((m) => (
                          <option key={m.id} value={m.id}>
                            {m.display_name}
                          </option>
                        ))}
                      {accountOptions(known.accounts, members).length > 0 && (
                        <optgroup label="Sharelo accounts">
                          {accountOptions(known.accounts, members).map((a) => (
                            <option key={a.profile_id} value={`p:${a.profile_id}`}>
                              {a.display_name} (account · {a.via_group})
                            </option>
                          ))}
                        </optgroup>
                      )}
                      <option value="new">Add as new person</option>
                      {!p.has_amounts && <option value="ignore">Not in this import</option>}
                    </select>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <Button variant="primary" disabled={busy || matchedFor !== currentId} data-testid="sw-preview" onClick={() => void s.runPreview()}>
            {preview ? "Preview again" : "Preview"}
          </Button>
        </div>
      )}
    </QueryState>
  );
}

function Actions({ s }: { s: S }) {
  const { preview, busy, acceptOther, setAcceptOther, typedRates, setTypedRates } = s;
  if (!preview) return null; // load-state: rendered only under a finished preview
  return (
    <>
      {preview.other_route_present && (
        <label className="flex items-start gap-2 text-sm" data-testid="sw-other-route">
          <input
            type="checkbox"
            className="mt-1 size-4"
            checked={acceptOther}
            onChange={(e) => {
              setAcceptOther(e.target.checked);
              void s.runPreview(e.target.checked);
            }}
          />
          <span>
            This group already holds this Splitwise history imported from a CSV export. Importing with the API key too counts every expense twice. Import anyway.
          </span>
        </label>
      )}
      <HomeRatesNote missing={preview.home_rates_missing ?? []} />
      {preview.refusal && (
        <div className="space-y-2">
          <ErrorText>{preview.refusal}</ErrorText>
          {preview.refusal_code === "rates_missing" && (
            <RatePrompt
              missing={preview.rates_missing ?? []}
              typed={typedRates}
              onType={(currency, text) => setTypedRates((prev) => ({ ...prev, [currency]: text }))}
              onCheck={s.checkRates}
              busy={busy}
            />
          )}
          {preview.imported_into && (
            <Button variant="secondary" className="w-full" disabled={busy} data-testid="sw-use-imported-into" onClick={() => void s.switchToImportedInto(preview.imported_into!.group_id)}>
              Use {preview.imported_into.name}
            </Button>
          )}
        </div>
      )}
      <Button variant="primary" className="w-full" disabled={busy || !preview.can_import} data-testid="sw-import" onClick={() => void s.runImport()}>
        {busy ? "Importing…" : preview.nothing_new ? "Import (nothing new)" : "Import"}
      </Button>
    </>
  );
}

function Summary({ s }: { s: S }) {
  const { queue, outcomes, byId } = s;
  return (
    <div className={SECTION} data-testid="sw-summary">
      <h2 className="font-semibold">Done</h2>
      <table className="w-full border-collapse text-sm" aria-label="Imported groups">
        <thead>
          <tr className="border-b border-line">
            <th className={TH}>Splitwise group</th>
            <th className={TH}>Result</th>
          </tr>
        </thead>
        <tbody>
          {queue.map((id) => {
            const o = outcomes[id];
            const name = byId(id)?.name ?? String(id);
            return (
              <tr key={id} className="border-b border-line-subtle last:border-b-0">
                <td className="px-3 py-2">{name}</td>
                <td className="px-3 py-2">
                  {o?.kind === "imported" ? (
                    <Link to={`/g/${o.result.group_id}/expenses`} className="text-primary">
                      {plural(o.result.created_expenses, "expense")}, {plural(o.result.created_payments, "payment")} → {o.result.group_name}
                    </Link>
                  ) : (
                    <span className="text-muted">skipped</span>
                  )}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
