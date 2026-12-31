import { useQueryClient } from "@tanstack/react-query";

import { sharingIds } from "../lib/sharing";
import { api, ApiError, type CategoryDefaults, type GroupDetail, type Me } from "../api";
import type { FormValues } from "../lib/expenseBody";
import { whoFromDefault } from "../lib/presets";
import { meKey } from "../auth";
import { CannotKeep, save, written, type FormBehind } from "../lib/outbox";
import { ReceiptFileError } from "../lib/receiptImage";
import type { SheetSubmit } from "./expenseForm";
import { groupKey } from "./GroupShell";

// Ticket 052: the expense writes and what follows them, shared by the phone Expenses page and the
// desktop side panel. Pending rows, toasts and which sheet is open stay with each caller.

export const SOLO_JOINED = "Someone joined this group — choose how to split.";

export const errorText = (e: unknown) => (e instanceof ApiError ? e.detail || e.code : e instanceof CannotKeep || e instanceof ReceiptFileError ? e.message : "Something went wrong");

/** 073: said when a saved expense could not be sent yet. */
export const keptText = (description: string) => `${description} waits on this device`;

export interface Reopen {
  draft: FormValues;
  error: string;
}

export function useExpenseActions(group: GroupDetail, defaults: CategoryDefaults | undefined) {
  const qc = useQueryClient();
  const base = `/groups/${group.id}`;
  const solo = group.is_solo;

  const refresh = () =>
    Promise.all([
      qc.invalidateQueries({ queryKey: ["expenses", group.id] }),
      qc.invalidateQueries({ queryKey: ["balances", group.id] }),
      qc.invalidateQueries({ queryKey: ["spent", group.id] }),
      qc.invalidateQueries({ queryKey: ["descriptions", group.id] }),
      qc.invalidateQueries({ queryKey: ["trip", group.id] }), // the trip card (081)
    ]);

  /** The stored expense, or null when it waits on this device (073). */
  const create = (s: Pick<SheetSubmit, "values" | "body" | "files">, form?: FormBehind) => save(written(group, qc.getQueryData<Me>(meKey), s.values, s.body), s.files, form);
  const patch = (id: number, body: Record<string, unknown>) => api("PATCH", `${base}/expenses/${id}/`, body);
  const destroy = (id: number) => api("DELETE", `${base}/expenses/${id}/`);
  /** 053 desktop bulk bar: one request, all or nothing on the server. */
  const bulk = (ids: number[], action: "set_category" | "delete", category?: number) =>
    api<{ updated?: number; deleted?: number }>("POST", `${base}/expenses/bulk/`, action === "set_category" ? { ids, action, category } : { ids, action });

  /** A form opened while solo, after someone joined elsewhere: refetch the group and, if it is
   *  shared now, reopen the shared form with every typed field and the category's default split. */
  const afterSoloRefusal = async (values: FormValues, e: unknown): Promise<Reopen> => {
    if (!(solo && e instanceof ApiError && e.status === 400)) return { draft: values, error: errorText(e) };
    const fresh = await qc.fetchQuery({ queryKey: groupKey(String(group.id)), queryFn: () => api<GroupDetail>("GET", `${base}/`), staleTime: 0 });
    if (fresh.is_solo) return { draft: values, error: errorText(e) };
    const ids = sharingIds(fresh);
    const payerId = fresh.my_member_id ?? ids[0];
    const { who, percent } = whoFromDefault(defaults?.[String(values.category)], ids.length, payerId, ids);
    return { draft: { ...values, payerId, who, percent, mode: "none", subset: ids }, error: SOLO_JOINED };
  };

  /** The reopen state after a failed add (`draft` is `values` itself unless the group changed); a failed group re-read still reopens with the first error. */
  const reopenAfter = async (values: FormValues, e: unknown): Promise<Reopen> => {
    try {
      return await afterSoloRefusal(values, e);
    } catch {
      return { draft: values, error: errorText(e) };
    }
  };

  return { refresh, create, patch, destroy, bulk, reopenAfter };
}
