// State and requests of the Splitwise API import (046/049/050/051), shared by the phone page
// (`SplitwiseApiImport.tsx`) and the desktop screen (053, `desktop/screens/DesktopSplitwiseApiImport.tsx`).
// The key lives in this hook's component state only (ADR 013): never in browser storage, a query
// cache, a URL or a log; a reload forgets it. Every request body is built here.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";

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
import { useHoldLayout } from "../desktop/useIsDesktop";
import { manualRatesFor, type ManualRate } from "../lib/rates";
import {
  defaultPeople,
  importFailureText,
  keyHeaders,
  loadStatsQueue,
  splitwiseErrorText,
  targetBody,
  type MemberRef,
  type People,
  type StatsState,
  type Target,
} from "../lib/splitwiseApi";
import { useSearchParams } from "react-router-dom";
import { defaultTarget, readImport } from "../lib/importRoute";

export type ApiStep = "connect" | "choose" | "group" | "summary";
export type Outcome = { kind: "imported"; result: SplitwiseApiImportResult } | { kind: "skipped" };

export function useSplitwiseApiImport() {
  const qc = useQueryClient();
  // 058: `/import?group=<id>` (an old group-settings link) preselects "Into an existing group".
  const [params] = useSearchParams();
  const preselect = readImport(params).group;
  const { data: me } = useMe();
  const myGroups = useQuery({ queryKey: ["groups"], queryFn: () => api<GroupSummary[]>("GET", "/groups/") });

  const [apiKey, setApiKey] = useState("");
  useHoldLayout(apiKey !== ""); // the key is kept nowhere else, and all later steps depend on it
  const [step, setStep] = useState<ApiStep>("connect");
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
      return { ...prev, [g.id]: defaultTarget(g.name, currency, preselect) };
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



  return {
    me,
    myGroups,
    apiKey,
    setApiKey,
    step,
    list,
    stats,
    ticked,
    targets,
    queue,
    index,
    target,
    members,
    myMemberId,
    people,
    setPeople,
    matchedFor,
    preview,
    setPreview,
    acceptOther,
    setAcceptOther,
    typedRates,
    setTypedRates,
    result,
    outcomes,
    busy,
    error,
    lostAnswer,
    currentId,
    peopleQuery,
    swGroups,
    byId,
    homeId,
    current,
    retryStats,
    connect,
    toggle,
    setTargetOf,
    start,
    runPreview,
    checkRates,
    runImport,
    next,
    skip,
    switchToImportedInto,
    persons,
  };
}

export type ApiImportState = ReturnType<typeof useSplitwiseApiImport>;
