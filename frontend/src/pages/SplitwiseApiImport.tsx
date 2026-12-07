// Splitwise API import (046): connect with a key → choose groups → per group match people,
// preview, import → summary. The key lives in this component's state only (ADR 013): never in
// browser storage, a query cache, a URL or a log; a reload forgets it.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";

import {
  api,
  type GroupDetail,
  type GroupSummary,
  type SplitwiseApiImportResult,
  type SplitwiseApiPreview,
  type SplitwiseGroupList,
  type SplitwiseGroupRow,
  type SplitwisePeople,
  type SplitwiseStats,
} from "../api";
import { useMe } from "../auth";
import Icon from "../components/Icon";
import { HomeRatesNote, RatePrompt } from "../components/RatePrompt";
import { Button, Card, ErrorText, INPUT, LoadFailure, QueryState } from "../components/ui";
import { formatMoney } from "../lib/money";
import { manualRatesFor, type ManualRate } from "../lib/rates";
import {
  accountOptions,
  balanceNumbers,
  balanceStatusLabel,
  canStart,
  choiceValue,
  dateRange,
  defaultPeople,
  explainLines,
  fromSelect,
  importFailureText,
  isRemembered,
  keyHeaders,
  loadStatsQueue,
  splitwiseErrorText,
  targetBody,
  type MemberRef,
  type People,
  type StatsState,
  type Target,
} from "../lib/splitwiseApi";

type Step = "connect" | "choose" | "group" | "summary";
type Outcome = { kind: "imported"; result: SplitwiseApiImportResult } | { kind: "skipped" };
type Balance = SplitwiseApiPreview["balances"][number];

const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;

function BalanceStatus({ b }: { b: Balance }) {
  if (b.status === "ok" || b.status === "ok_adjusted") return <span className="text-sm">{balanceStatusLabel(b.status)}</span>;
  if (b.status === "not_compared") return <span className="text-sm text-muted">{balanceStatusLabel(b.status)}</span>;
  return (
    <span className="inline-flex items-center gap-1 text-sm text-danger">
      <Icon name="over" size={16} />
      {balanceStatusLabel(b.status)}
    </span>
  );
}

export default function SplitwiseApiImport() {
  const qc = useQueryClient();
  const { data: me } = useMe();
  const myGroups = useQuery({ queryKey: ["groups"], queryFn: () => api<GroupSummary[]>("GET", "/groups/") });

  const [apiKey, setApiKey] = useState("");
  const [step, setStep] = useState<Step>("connect");
  const [list, setList] = useState<SplitwiseGroupList | null>(null);
  const [stats, setStats] = useState<Record<number, StatsState>>({});
  const [ticked, setTicked] = useState<number[]>([]);
  const [targets, setTargets] = useState<Record<number, Target>>({});
  const [queue, setQueue] = useState<number[]>([]);
  const [index, setIndex] = useState(0);
  const [target, setTarget] = useState<Target | null>(null);
  const [members, setMembers] = useState<MemberRef[]>([]);
  const [myMemberId, setMyMemberId] = useState<number | null>(null);
  const [people, setPeople] = useState<People>({});
  // 050: the Splitwise group whose starting choices were set from the remembered matches.
  const [matchedFor, setMatchedFor] = useState<number | null>(null);
  const [preview, setPreview] = useState<SplitwiseApiPreview | null>(null);
  const [acceptOther, setAcceptOther] = useState(false);
  // 049: rates typed after a `rates_missing` refusal; the same list goes with the import.
  const [typedRates, setTypedRates] = useState<Record<string, string>>({});
  const [manualRates, setManualRates] = useState<ManualRate[]>([]);
  const [result, setResult] = useState<SplitwiseApiImportResult | null>(null);
  const [outcomes, setOutcomes] = useState<Record<number, Outcome>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [lostAnswer, setLostAnswer] = useState(false);
  const alive = useRef(true);
  const queueRef = useRef<number[]>([]);
  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);

  // 050: accounts and remembered matches, read when "Match people" opens for each group (keyed
  // by the Splitwise group), so a group imported a moment ago is already remembered.
  const currentId = queue[index];
  const targetGroupId = step === "group" && target?.kind === "existing" ? target.groupId : null;
  const peopleQuery = useQuery({
    queryKey: ["splitwise-people", currentId, targetGroupId],
    queryFn: () => api<SplitwisePeople>("GET", `/splitwise/people/${targetGroupId === null ? "" : `?group=${targetGroupId}`}`),
    enabled: step === "group" && currentId !== undefined && target !== null,
    staleTime: 0,
  });
  // The starting choices wait for the remembered matches, then are set once per group.
  const currentStats = currentId === undefined ? undefined : stats[currentId];
  const currentPeople = currentStats?.state === "ok" ? currentStats.stats.people : null;
  useEffect(() => {
    if (step !== "group" || currentId === undefined || matchedFor === currentId) return;
    if (!peopleQuery.isSuccess || currentPeople === null) return;
    setPeople(defaultPeople(currentPeople, members, myMemberId, peopleQuery.data.remembered));
    setMatchedFor(currentId);
  }, [step, currentId, matchedFor, peopleQuery.isSuccess, peopleQuery.data, currentPeople, members, myMemberId]);

  if (me && !me.profile) {
    return (
      <section className="px-5 py-6">
        <p className="text-muted">Sign in with an account to import from Splitwise.</p>
      </section>
    );
  }

  const headers = keyHeaders(apiKey);
  const swGroups: SplitwiseGroupRow[] = list?.groups ?? [];
  const byId = (id: number) => swGroups.find((g) => g.id === id);
  const homeId = me?.profile?.main_group_id ?? null;
  const current = currentId === undefined ? undefined : byId(currentId);

  const fetchStats = (id: number) => api<SplitwiseStats>("POST", "/splitwise/stats/", { splitwise_group_id: id }, headers);

  const loadAllStats = (ids: number[]) => {
    setStats(Object.fromEntries(ids.map((id) => [id, { state: "loading" } as StatsState])));
    void loadStatsQueue(ids, fetchStats, (id, s) => setStats((prev) => ({ ...prev, [id]: s })), () => !alive.current);
  };

  const retryStats = (id: number) => {
    setStats((prev) => ({ ...prev, [id]: { state: "loading" } }));
    void loadStatsQueue([id], fetchStats, (gid, s) => setStats((prev) => ({ ...prev, [gid]: s })), () => !alive.current);
  };

  const connect = async () => {
    setBusy(true);
    setError(null);
    try {
      const res = await api<SplitwiseGroupList>("POST", "/splitwise/groups/", {}, headers);
      setList(res);
      setTicked([]);
      setTargets({});
      setStep("choose");
      loadAllStats(res.groups.map((g) => g.id));
    } catch (e) {
      setError(splitwiseErrorText(e));
    } finally {
      setBusy(false);
    }
  };

  const toggle = (g: SplitwiseGroupRow) => {
    setTicked((prev) => (prev.includes(g.id) ? prev.filter((id) => id !== g.id) : [...prev, g.id]));
    setTargets((prev) => {
      if (prev[g.id]) return prev;
      const s = stats[g.id];
      const currency = s?.state === "ok" ? s.stats.suggested_currency : "EUR";
      return { ...prev, [g.id]: { kind: "new", name: g.name, currency } };
    });
  };

  const setTargetOf = (id: number, t: Target) => setTargets((prev) => ({ ...prev, [id]: t }));

  /** Opens "Match people" for group `i` of queue `q` (state may not have re-rendered yet). */
  const openGroup = async (q: number[], i: number, t?: Target) => {
    if (i >= q.length) {
      setStep("summary");
      return;
    }
    const id = q[i];
    const into = t ?? targets[id];
    setBusy(true);
    setError(null);
    setPreview(null);
    setResult(null);
    setLostAnswer(false);
    setAcceptOther(false);
    setTypedRates({});
    setManualRates([]);
    try {
      const s = stats[id];
      let personList = s?.state === "ok" ? s.stats.people : null;
      if (!personList) {
        const fresh = await fetchStats(id);
        setStats((prev) => ({ ...prev, [id]: { state: "ok", stats: fresh } }));
        personList = fresh.people;
      }
      let ms: MemberRef[] = [];
      let mine: number | null = null;
      if (into.kind === "existing" && into.groupId !== null) {
        const detail = await api<GroupDetail>("GET", `/groups/${into.groupId}/`);
        ms = detail.members.map((m) => ({ id: m.id, display_name: m.display_name, profile_id: m.profile_id }));
        mine = detail.my_member_id;
      }
      setIndex(i);
      setTarget(into);
      setMembers(ms);
      setMyMemberId(mine);
      setPeople({});
      setMatchedFor(null);
      setStep("group");
    } catch (e) {
      setError(splitwiseErrorText(e));
    } finally {
      setBusy(false);
    }
  };

  const start = async () => {
    const ordered = swGroups.map((g) => g.id).filter((id) => ticked.includes(id));
    setQueue(ordered);
    queueRef.current = ordered;
    setOutcomes({});
    await openGroup(ordered, 0);
  };

  const requestBody = (accept: boolean, rates: ManualRate[] = manualRates) => ({
    splitwise_group_id: currentId,
    target: target ? targetBody(target) : null,
    people,
    accept_other_route: accept,
    ...(rates.length > 0 ? { manual_rates: rates } : {}),
  });

  const runPreview = async (accept = acceptOther, rates: ManualRate[] = manualRates) => {
    setBusy(true);
    setError(null);
    setLostAnswer(false);
    try {
      setPreview(await api<SplitwiseApiPreview>("POST", "/splitwise/preview/", requestBody(accept, rates), headers));
    } catch (e) {
      setError(splitwiseErrorText(e));
    } finally {
      setBusy(false);
    }
  };

  const checkRates = () => {
    const rates = preview ? manualRatesFor(preview.rates_missing ?? [], typedRates, manualRates) : null;
    if (rates === null) return;
    setManualRates(rates);
    void runPreview(acceptOther, rates);
  };

  const runImport = async () => {
    setBusy(true);
    setError(null);
    setLostAnswer(false);
    try {
      const res = await api<SplitwiseApiImportResult>("POST", "/splitwise/import/", requestBody(acceptOther), headers);
      setResult(res);
      setOutcomes((prev) => ({ ...prev, [currentId]: { kind: "imported", result: res } }));
      await qc.invalidateQueries({ queryKey: ["groups"] });
      await qc.invalidateQueries({ queryKey: ["splitwise-people"] });
    } catch (e) {
      const failure = importFailureText(e);
      setError(failure.text);
      setLostAnswer(failure.maybeDone);
      if (failure.maybeDone) setPreview(null);
    } finally {
      setBusy(false);
    }
  };

  const next = async () => {
    await openGroup(queueRef.current, index + 1);
  };

  const skip = async () => {
    setOutcomes((prev) => ({ ...prev, [currentId]: { kind: "skipped" } }));
    await next();
  };

  const switchToImportedInto = async (groupId: number) => {
    const t: Target = { kind: "existing", groupId };
    setTargetOf(currentId, t);
    await openGroup(queueRef.current, index, t);
  };

  const persons = (() => {
    const s = currentId === undefined ? undefined : stats[currentId];
    return s?.state === "ok" ? s.stats.people : [];
  })();


  return (
    <section className="space-y-4 px-5 py-6" data-testid="sw-api-page">
      <div className="flex items-center justify-between gap-2">
        <h1 className="font-heading text-lg font-semibold">Import from Splitwise</h1>
        <Link to="/groups" className="min-h-11 content-center text-sm text-primary">
          Back
        </Link>
      </div>

      {step === "connect" && (
        <Card className="space-y-3" data-testid="sw-connect">
          <p className="text-sm text-muted">
            Get your API key at secure.splitwise.com/apps → Register your application → API key. Sharelo uses it only while this page is
            open; it is never stored.
          </p>
          <label className="block space-y-1">
            <span className="text-sm font-medium">Splitwise API key</span>
            <input
              type="password"
              autoComplete="off"
              spellCheck={false}
              className={INPUT}
              value={apiKey}
              data-testid="sw-key"
              onChange={(e) => setApiKey(e.target.value)}
            />
          </label>
          <Button variant="primary" className="w-full" disabled={busy || !apiKey.trim()} data-testid="sw-fetch" onClick={connect}>
            {busy ? "Fetching…" : "Fetch my groups"}
          </Button>
          {error && <ErrorText>{error}</ErrorText>}
        </Card>
      )}

      {step === "choose" && list && (
        <div className="space-y-3" data-testid="sw-choose">
          <p className="text-sm text-muted">Tick the groups to bring over. Each one is checked against Splitwise's balances before it is imported.</p>
          {swGroups.length === 0 && ( // load-state: `list` is a finished request's answer, not a query
            <p className="text-muted">Your Splitwise account has no groups.</p>
          )}
          {swGroups.map((g) => {
            const s = stats[g.id];
            const on = ticked.includes(g.id);
            const t = targets[g.id];
            return (
              <Card key={g.id} className="space-y-2" data-testid={`sw-card-${g.id}`}>
                <label className="flex min-h-11 items-center gap-3">
                  <input type="checkbox" className="size-5" checked={on} data-testid={`sw-tick-${g.id}`} onChange={() => toggle(g)} />
                  <span className="font-semibold break-words">{g.name}</span>
                </label>
                <p className="text-sm text-muted">{g.members.map((m) => m.name).join(", ")}</p>
                {g.imported_into.map((i) => (
                  <p key={i.group_id} className="text-sm text-owe">
                    Imported before into {i.name}
                  </p>
                ))}
                {g.imported_elsewhere && <p className="text-sm text-owe">Imported before by someone else</p>}
                <div aria-live="polite" data-testid={`sw-stats-${g.id}`}>
                  {(!s || s.state === "loading") && <p className="text-sm text-muted">Loading…</p>}
                  {s?.state === "ok" && (
                    <p className="text-sm">
                      {plural(s.stats.expenses, "expense")} · {plural(s.stats.payments, "payment")} · {dateRange(s.stats)} ·{" "}
                      {Object.keys(s.stats.currencies).join(", ") || s.stats.suggested_currency}
                    </p>
                  )}
                  {s?.state === "error" && (
                    <div className="flex items-center justify-between gap-2">
                      <ErrorText>{s.text}</ErrorText>
                      <Button variant="ghost" onClick={() => retryStats(g.id)}>
                        Retry
                      </Button>
                    </div>
                  )}
                </div>
                {on && t && (
                  <div className="space-y-2 border-t border-line pt-2">
                    <label className="flex min-h-11 items-center gap-2">
                      <input
                        type="radio"
                        name={`target-${g.id}`}
                        checked={t.kind === "new"}
                        data-testid={`sw-target-new-${g.id}`}
                        onChange={() => setTargetOf(g.id, { kind: "new", name: g.name, currency: s?.state === "ok" ? s.stats.suggested_currency : "EUR" })}
                      />
                      <span className="text-sm">New Sharelo group</span>
                    </label>
                    {t.kind === "new" && (
                      <div className="grid grid-cols-[1fr_6rem] gap-2">
                        <input
                          className={INPUT}
                          aria-label="New group name"
                          value={t.name}
                          maxLength={100}
                          onChange={(e) => setTargetOf(g.id, { ...t, name: e.target.value })}
                        />
                        <input
                          className={INPUT}
                          aria-label="Currency"
                          value={t.currency}
                          maxLength={3}
                          data-testid={`sw-currency-${g.id}`}
                          onChange={(e) => setTargetOf(g.id, { ...t, currency: e.target.value.toUpperCase() })}
                        />
                        <p className="col-span-2 text-sm text-muted">{homeId === null ? "A group of its own." : "Linked to your Home."}</p>
                      </div>
                    )}
                    <label className="flex min-h-11 items-center gap-2">
                      <input
                        type="radio"
                        name={`target-${g.id}`}
                        checked={t.kind === "existing"}
                        data-testid={`sw-target-existing-${g.id}`}
                        onChange={() => setTargetOf(g.id, { kind: "existing", groupId: null })}
                      />
                      <span className="text-sm">Into an existing group</span>
                    </label>
                    {t.kind === "existing" && (
                      <>
                        {myGroups.isError && (
                          <LoadFailure label="your groups" error={myGroups.error} retrying={myGroups.isFetching} onRetry={() => void myGroups.refetch()} />
                        )}
                        <select
                          className={INPUT}
                          aria-label="Existing group"
                          data-testid={`sw-existing-${g.id}`}
                          value={t.groupId === null ? "" : String(t.groupId)}
                          onChange={(e) => setTargetOf(g.id, { kind: "existing", groupId: e.target.value ? Number(e.target.value) : null })}
                        >
                          <option value="">Choose a group…</option>
                          {(myGroups.data ?? []).map((mg) => (
                            <option key={mg.id} value={mg.id}>
                              {mg.name} ({mg.currency})
                            </option>
                          ))}
                        </select>
                      </>
                    )}
                  </div>
                )}
              </Card>
            );
          })}
          <Button variant="primary" className="w-full" disabled={busy || !canStart(ticked, targets)} data-testid="sw-start" onClick={start}>
            Start importing ({ticked.length})
          </Button>
          {error && <ErrorText>{error}</ErrorText>}
        </div>
      )}

      {step === "group" && current && target && (
        <div className="space-y-3" data-testid="sw-group">
          <p className="text-sm text-muted">
            Group {index + 1} of {queue.length}
          </p>
          <h2 className="font-heading text-md font-semibold break-words">
            {current.name} → {target.kind === "new" ? `new group “${target.name}”` : (myGroups.data ?? []).find((g) => g.id === target.groupId)?.name ?? "existing group"}
          </h2>

          {!result && (
            <QueryState query={peopleQuery} label="your earlier matches">
              {(known) => (
            <Card className="space-y-3" data-testid="sw-match">
              <h3 className="font-semibold">Match people</h3>
              {persons.map((p) => (
                <label key={p.sw_user_id} className="block space-y-1">
                  <span className="flex flex-wrap items-baseline gap-x-2 text-sm font-medium break-words">
                    {p.name}
                    {isRemembered(p.sw_user_id, people[String(p.sw_user_id)], known.remembered) && (
                      <span className="text-xs font-normal text-muted" data-testid={`sw-remembered-${p.sw_user_id}`}>
                        remembered from an earlier import
                      </span>
                    )}
                  </span>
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
                </label>
              ))}
              <Button
                variant="primary"
                className="w-full"
                disabled={busy || matchedFor !== currentId}
                data-testid="sw-preview"
                onClick={() => runPreview()}
              >
                {preview ? "Preview again" : "Preview"}
              </Button>
            </Card>
              )}
            </QueryState>
          )}

          {lostAnswer && (
            <Card variant="soft" className="space-y-2" data-testid="sw-lost-answer">
              <p className="text-sm">{error}</p>
              <Button variant="primary" className="w-full" disabled={busy} onClick={() => runPreview()}>
                Preview again
              </Button>
            </Card>
          )}

          {preview && !result && (
            <Card className="space-y-3" data-testid="sw-preview-card">
              <h3 className="font-semibold">Preview</h3>
              <ul className="space-y-1 text-sm" data-testid="sw-counts">
                <li>{plural(preview.counts.expenses, "shared expense")}</li>
                <li>{plural(preview.counts.personal, "personal expense")}</li>
                <li>{plural(preview.counts.payments, "payment")}</li>
                {preview.counts.foreign > 0 && <li>{plural(preview.counts.foreign, "row")} in another currency, converted at ECB rates</li>}
                {preview.counts.existing > 0 && <li>{preview.counts.existing} already imported, skipped</li>}
                {preview.counts.deleted_skipped > 0 && <li>{preview.counts.deleted_skipped} deleted in Splitwise, skipped</li>}
                {preview.counts.zero_cost_skipped > 0 && <li>{preview.counts.zero_cost_skipped} with no amount, skipped</li>}
                {preview.counts.unknown_categories > 0 && (
                  <li>
                    {preview.counts.unknown_categories} with a category we do not have ({preview.unknown_category_names.join(", ")}), put under
                    Uncategorized › General
                  </li>
                )}
              </ul>
              {preview.nothing_new && <p className="text-sm font-medium">Nothing new to import.</p>}

              {preview.rows.length > 0 && (
                <div className="space-y-1" data-testid="sw-rows">
                  <h4 className="text-sm font-semibold">First {preview.rows.length} rows</h4>
                  <ul className="divide-y divide-line text-sm">
                    {preview.rows.map((r) => (
                      <li key={r.sw_id} className="flex justify-between gap-2 py-1">
                        <span className="min-w-0 break-words">
                          {r.date} · {r.description}
                          <span className="block text-muted">
                            {r.kind === "payment" ? `${r.paid_by.join(", ")} paid ${r.paid_to}` : `paid by ${r.paid_by.join(", ")}`}
                            {r.original_currency ? ` · ${formatMoney(r.original_amount_cents ?? 0)} ${r.original_currency}` : ""}
                          </span>
                        </span>
                        <span className="shrink-0 tabular-nums">{formatMoney(r.amount_cents)}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              {preview.balances.length > 0 && (
                <div className="space-y-1" data-testid="sw-balances">
                  <h4 className="text-sm font-semibold">Balances: Splitwise / after import</h4>
                  <ul className="divide-y divide-line">
                    {preview.balances.map((b) => (
                      <li key={`${b.currency}-${b.name}`} className="space-y-0.5 py-1">
                        {/* 051: both numbers carry their currency now, so they get their own line instead of squeezing the name. */}
                        <div className="flex flex-col text-sm">
                          <span className="min-w-0 break-words font-medium">{b.name}</span>
                          <span className="min-w-0 break-words tabular-nums" data-testid="sw-balance-numbers">
                            {balanceNumbers(b)}
                          </span>
                        </div>
                        <BalanceStatus b={b} />
                        {b.explain && (
                          <div className="space-y-0.5 pl-3 text-sm" data-testid={`sw-why-${b.currency}-${b.name}`}>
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
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              {preview.other_route_present && (
                <label className="flex items-start gap-2 text-sm" data-testid="sw-other-route">
                  <input
                    type="checkbox"
                    className="mt-1 size-5"
                    checked={acceptOther}
                    onChange={(e) => {
                      setAcceptOther(e.target.checked);
                      void runPreview(e.target.checked);
                    }}
                  />
                  <span>
                    This group already holds this Splitwise history imported from a CSV export. Importing with the API key too counts every
                    expense twice. Import anyway.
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
                      onCheck={checkRates}
                      busy={busy}
                    />
                  )}
                  {preview.imported_into && (
                    <Button variant="secondary" className="w-full" disabled={busy} data-testid="sw-use-imported-into" onClick={() => switchToImportedInto(preview.imported_into!.group_id)}>
                      Use {preview.imported_into.name}
                    </Button>
                  )}
                </div>
              )}
              <Button variant="primary" className="w-full" disabled={busy || !preview.can_import} data-testid="sw-import" onClick={runImport}>
                {busy ? "Importing…" : preview.nothing_new ? "Import (nothing new)" : "Import"}
              </Button>
            </Card>
          )}

          {error && !lostAnswer && <ErrorText>{error}</ErrorText>}

          {result && (
            <Card className="space-y-2" data-testid="sw-result">
              <p className="font-medium">
                Imported {plural(result.created_expenses, "expense")} and {plural(result.created_payments, "payment")} into {result.group_name}.
              </p>
              {result.accounts_added.length > 0 && (
                <p className="text-sm" data-testid="sw-accounts-added">
                  Added with their account: {result.accounts_added.map((m) => m.display_name).join(", ")}
                </p>
              )}
              <Button variant="primary" className="w-full" data-testid="sw-next" onClick={next}>
                {index + 1 < queue.length ? "Next group" : "Finish"}
              </Button>
            </Card>
          )}
          {!result && (
            <Button variant="ghost" className="w-full" disabled={busy} data-testid="sw-skip" onClick={skip}>
              Skip this group
            </Button>
          )}
        </div>
      )}

      {step === "summary" && (
        <Card className="space-y-2" data-testid="sw-summary">
          <h2 className="font-semibold">Done</h2>
          <ul className="space-y-2">
            {queue.map((id) => {
              const o = outcomes[id];
              const name = byId(id)?.name ?? String(id);
              return (
                <li key={id} className="text-sm">
                  {o?.kind === "imported" ? (
                    <Link to={`/g/${o.result.group_id}/expenses`} className="text-primary">
                      {name}: {plural(o.result.created_expenses, "expense")}, {plural(o.result.created_payments, "payment")} → {o.result.group_name}
                    </Link>
                  ) : (
                    <span className="text-muted">{name}: skipped</span>
                  )}
                </li>
              );
            })}
          </ul>
        </Card>
      )}
    </section>
  );
}
