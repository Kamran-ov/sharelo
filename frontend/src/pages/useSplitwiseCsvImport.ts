// State and requests of the Splitwise CSV import (035/045/049/050), shared by the phone page
// (`SplitwiseImport.tsx`) and the desktop screen (053, `desktop/screens/DesktopSplitwiseImport.tsx`).
// Every request body is built here, so both layouts send the same form.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { api, ApiError, type GroupDetail, type SplitwiseCsvImportResult, type SplitwiseCsvPreview, type SplitwisePeople } from "../api";
import { useMe } from "../auth";
import { useHoldLayout } from "../desktop/useIsDesktop";
import { manualRatesFor, type ManualRate } from "../lib/rates";
import { csvForm, initialMatches, markersPayload, peoplePayload, type Markers, type Matches, type PersonalChoices } from "../lib/splitwiseImport";
import { groupKey } from "./GroupShell";

export const errorText = (e: unknown) => (e instanceof ApiError ? e.detail || e.code : "Something went wrong");

export type CsvStep = "upload" | "match" | "advanced" | "preview" | "done";
type PersonalCounts = SplitwiseCsvPreview["counts"]["personal"];

export function useSplitwiseCsvImport(group: GroupDetail) {
  const { data: me } = useMe();
  const qc = useQueryClient();
  // 050: accounts that can be added, offered next to the members.
  const known = useQuery({
    queryKey: ["splitwise-people", "csv", group.id],
    queryFn: () => api<SplitwisePeople>("GET", `/splitwise/people/?group=${group.id}`),
  });
  const [step, setStep] = useState<CsvStep>("upload");
  const [file, setFile] = useState<File | null>(null);
  useHoldLayout(file !== null);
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

  /** A changed match makes the preview stale: back to the match step. */
  const setMatch = (name: string, choice: Matches[string]) => {
    setMatches((m) => ({ ...m, [name]: choice }));
    setPreview(null);
    setPersonal({});
    setMarkers({});
    setStep("match");
  };

  const switchDateOrder = async () => {
    const next = dateOrder === "dmy" ? "mdy" : "dmy";
    setDateOrder(next);
    if (file) await loadSummary(file, next);
  };

  const f = summary?.file;
  const showWhole = preview?.balances.some((b) => b.whole_group_cents !== null) ?? false;
  const needsAccept = preview?.refusal_code === "deleted_rows_not_accepted" || (acceptDeleted && (preview?.deleted_here.length ?? 0) > 0);
  const nothingNew = preview !== null && preview.refusal_code === null && preview.counts.expenses + preview.counts.payments === 0;

  return {
    me,
    known,
    step,
    setStep,
    file,
    summary,
    preview,
    setPreview,
    matches,
    setMatches,
    setMatch,
    dateOrder,
    setDateOrder,
    switchDateOrder,
    acceptDeleted,
    setAcceptDeleted,
    acceptOther,
    setAcceptOther,
    result,
    busy,
    error,
    personal,
    setPersonal,
    markersOn,
    setMarkersOn,
    markers,
    setMarkers,
    markerCounts,
    markerError,
    bulkName,
    setBulkName,
    typedRates,
    setTypedRates,
    people,
    loadSummary,
    choosePersonal,
    onFile,
    loadPreview,
    checkRates,
    doImport,
    f,
    showWhole,
    needsAccept,
    nothingNew,
  };
}

export type CsvImportState = ReturnType<typeof useSplitwiseCsvImport>;
