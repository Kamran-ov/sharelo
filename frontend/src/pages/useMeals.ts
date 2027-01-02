import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { api, ApiError, type GroupDetail, type Schemas } from "../api";
import { useMe } from "../auth";
import { useOnline } from "../lib/connection";
import { language, storeChoices, type Choices, type CookedBody, type MealsData, type RuleKind } from "../lib/meals";
import { newId } from "../lib/newId";
import type { PantryData } from "../lib/pantry";
import type { ShoppingListData } from "../lib/shopping";
import { errorText } from "./useExpenseActions";
import { newest, pantryKey, shoppingKey } from "./useShopping";

export const mealsPath = (groupId: number) => `/groups/${groupId}/meals/`;
const mealsKey = (groupId: number) => ["meals", groupId] as const;
/** How often a phone looks while somebody waits for Claude. */
export const ASK_AGAIN_MS = 3_000;

const useMealsQuery = (groupId: number, enabled: boolean) => {
  const online = useOnline();
  return useQuery({
    queryKey: mealsKey(groupId),
    queryFn: () => api<MealsData>("GET", mealsPath(groupId)),
    enabled,
    retry: false,
    // What is at home changes on the other pages and on other phones.
    refetchOnMount: "always",
    refetchOnWindowFocus: "always",
    refetchInterval: (q) => (online && q.state.data?.asking ? ASK_AGAIN_MS : false),
  });
};

/** Whether this person has a way to the page: they can ask, or somebody in the group already did (096). */
export function useHasMeals(group: GroupDetail): boolean {
  const { data: me } = useMe();
  const can = Boolean(me?.ai);
  const { data } = useMealsQuery(group.id, me !== undefined && !can);
  return can || Boolean(data && (data.round || data.asking || data.favourites.length > 0 || data.plan.length > 0));
}

/** Everything on the page. Changes need a connection, except those of the shopping list. */
export function useMeals(group: GroupDetail) {
  const qc = useQueryClient();
  const meals = useMealsQuery(group.id, true);
  const [error, setError] = useState<{ code: string; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [asking, setAsking] = useState(false);
  const base = mealsPath(group.id);

  const show = async (answer: MealsData) => {
    await qc.cancelQueries({ queryKey: mealsKey(group.id) }); // one that left before must not come after it
    qc.setQueryData(mealsKey(group.id), answer);
  };
  const failed = (e: unknown) => setError({ code: e instanceof ApiError ? e.code : "", text: errorText(e) });
  const change = async (method: "POST" | "PATCH" | "DELETE", path: string, body?: unknown): Promise<boolean> => {
    setBusy(true);
    setError(null);
    try {
      await show(await api<MealsData>(method, `${base}${path}`, body));
      return true;
    } catch (e) {
      failed(e);
      return false;
    } finally {
      setBusy(false);
    }
  };

  /** One question. The server may want it a second time, with the same id, and never a third time. */
  const ask = async (choices: Choices) => {
    storeChoices(group.id, choices);
    const body = { id: newId(), ...choices, language: language() };
    setAsking(true);
    setError(null);
    try {
      const first = await api<MealsData>("POST", `${base}rounds/`, body);
      await show(first);
      if (first.round?.uid === body.id && first.round.again) await show(await api<MealsData>("POST", `${base}rounds/`, body));
    } catch (e) {
      // The other phone is asking: its result is shown here too.
      if (!(e instanceof ApiError && e.code === "round_running")) failed(e);
      void meals.refetch();
    } finally {
      setAsking(false);
    }
  };

  const cook = async (uid: string, body: CookedBody): Promise<Schemas["CookedResult"] | null> => {
    setBusy(true);
    setError(null);
    try {
      const done = await api<Schemas["CookedResult"]>("POST", `${base}${uid}/cooked`, body);
      await show(done.meals);
      qc.setQueryData<ShoppingListData>(shoppingKey(group.id), (now) => newest(now, done.list));
      qc.setQueryData<PantryData>(pantryKey(group.id), (now) => newest(now, done.pantry));
      return done;
    } catch (e) {
      failed(e);
      return null;
    } finally {
      setBusy(false);
    }
  };

  return {
    meals,
    data: meals.data,
    asking: asking || Boolean(meals.data?.asking),
    busy,
    error,
    clearError: () => setError(null),
    ask,
    cook,
    rule: (kind: RuleKind, name: string, on: boolean) => change("POST", "rules/", { kind, name, on }),
    favourite: (uid: string, on: boolean) => change("PATCH", `${uid}/`, { favourite: on }),
    notThis: (uid: string, on: boolean) => change("PATCH", `${uid}/`, { not_this: on }),
    plan: (meal: string, day: string, id = newId()) => change("POST", "plan/", { id, meal, day }),
    unplan: (id: string) => change("DELETE", `plan/${id}/`),
  };
}
export type MealsPage = ReturnType<typeof useMeals>;
