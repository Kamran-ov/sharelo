import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { api, ApiError, type CategoryNode, type GroupDetail, type MerchantMemory, type ShopRule } from "../api";
import { useServerZone } from "../auth";
import AlwaysSkipped from "../components/AlwaysSkipped";
import { INPUT, LoadFailure, LoadingBlock } from "../components/ui";
import { dateInZone } from "../lib/dates";
import { splitLabel, type Params } from "../lib/bankImport";
import { storedPercent } from "../lib/presets";
import { endedNamed, restsText, sharingIds } from "../lib/sharing";
import { useCategories, pickerTree } from "../lib/categories";

/** A rule that adds rows; an always-skip rule (064) has no category or split. */
export type AddRule = ShopRule & { category: number; preset: string };
export const addRules = (rules: ShopRule[]): AddRule[] => rules.filter((r): r is AddRule => r.action !== "skip");

export type Who = "half" | "personal" | "all_other" | "custom" | "kept";

export function whoOf(rule: ShopRule): Who {
  if (rule.preset === "equal") return "half";
  if (rule.preset === "personal") return "personal";
  if (rule.preset === "full_for_other") return "all_other";
  if (rule.preset === "percentage") return "custom";
  return "kept";
}

/** 076: a split that names somebody whose access ended is shown as kept; the server does not use it. */
export const whoInGroup = (group: GroupDetail, rule: ShopRule): Who => (endedNamed(group, rule.params) ? "kept" : whoOf(rule));

/** Same choices as the default-split selector; `kept` leaves a split the form cannot express unchanged. */
export function presetBody(who: Who, percent: number, rule: AddRule): { preset: string; params: Params } {
  if (who === "half") return { preset: "equal", params: {} };
  if (who === "personal") return { preset: "personal", params: {} };
  if (who === "all_other") return { preset: "full_for_other", params: {} };
  if (who === "custom") return { preset: "percentage", params: { percent_payer: percent } };
  return { preset: rule.preset, params: rule.params as Params };
}

function RuleEditor({ group, rule, tree, onClose }: { group: GroupDetail; rule: AddRule; tree: CategoryNode[]; onClose: () => void }) {
  const qc = useQueryClient();
  const me = group.my_member_id ?? 0;
  const two = sharingIds(group).length === 2;
  const [text, setText] = useState(rule.match_text);
  const [category, setCategory] = useState(rule.category);
  const [who, setWho] = useState<Who>(whoInGroup(group, rule));
  const [percent, setPercent] = useState(storedPercent(rule.params as Params, me) ?? 50);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const save = async () => {
    setSaving(true);
    try {
      await api("PATCH", `/groups/${group.id}/shop-rules/${rule.id}/`, { match_text: text, category, ...presetBody(who, percent, rule) });
      await qc.invalidateQueries({ queryKey: ["shop-rules", group.id] });
      onClose();
    } catch (e) {
      setError(e instanceof ApiError ? e.detail || e.code : "Could not save");
    } finally {
      setSaving(false);
    }
  };
  return (
    <form
      className="space-y-2 rounded-md bg-sunken p-3"
      aria-label={`Edit rule ${rule.match_text}`}
      onSubmit={(e) => {
        e.preventDefault();
        void save();
      }}
    >
      <label className="block">
        <span className="text-sm text-muted">Shop text</span>
        <input className={INPUT} value={text} onChange={(e) => setText(e.target.value)} required />
      </label>
      <select aria-label="Rule category" className="min-h-11 w-full rounded-md border border-line px-2 bg-card" value={category} onChange={(e) => setCategory(Number(e.target.value))}>
        {pickerTree(tree, category).map((p) => (
          <optgroup key={p.id} label={p.name}>
            {p.children.map((k) => (
              <option key={k.id} value={k.id}>
                {k.name}
              </option>
            ))}
          </optgroup>
        ))}
      </select>
      <select aria-label="Rule split" className="min-h-11 w-full rounded-md border border-line px-2 bg-card" value={who} onChange={(e) => setWho(e.target.value as Who)}>
        <option value="half">{two ? "50/50" : "Equal"}</option>
        <option value="personal">Only me</option>
        {two && <option value="all_other">All the other</option>}
        {two && <option value="custom">Custom %</option>}
        {who === "kept" && <option value="kept">Other (kept)</option>}
      </select>
      {who === "custom" && (
        <input
          type="number"
          min={0}
          max={100}
          step={5}
          aria-label="Payer's percent"
          className="min-h-11 w-24 rounded-md border border-line px-2 bg-card"
          value={percent}
          onChange={(e) => setPercent(Number(e.target.value))}
        />
      )}
      {error && (
        <p role="alert" className="break-words text-sm text-danger">
          {error}
        </p>
      )}
      <div className="grid grid-cols-2 gap-2">
        <button type="button" className="min-h-11 rounded-md border border-line bg-card font-medium" onClick={onClose}>
          Cancel
        </button>
        <button type="submit" disabled={saving} className="min-h-11 rounded-md bg-primary font-semibold text-on-primary disabled:opacity-50">
          Save
        </button>
      </div>
    </form>
  );
}

export default function ShopRules({ group }: { group: GroupDetail }) {
  const qc = useQueryClient();
  const zone = useServerZone();
  const tree = useCategories(group.id);
  const rules = useQuery({ queryKey: ["shop-rules", group.id], queryFn: () => api<ShopRule[]>("GET", `/groups/${group.id}/shop-rules/`) });
  const [editing, setEditing] = useState<number | null>(null);
  const [confirm, setConfirm] = useState<number | null>(null);
  const [removeError, setRemoveError] = useState<{ id: number; text: string } | null>(null);
  const [removing, setRemoving] = useState(false);
  if (rules.isError || tree.isError) {
    const failed = [rules, tree].filter((q) => q.isError);
    return <LoadFailure label="shop rules" error={failed[0].error} retrying={failed.some((q) => q.isFetching)} onRetry={() => failed.forEach((q) => void q.refetch())} />;
  }
  if (!rules.data || !tree.data) return <LoadingBlock label="shop rules" />;
  const memberIds = sharingIds(group);
  const adding = addRules(rules.data);
  const remove = async (id: number) => {
    setRemoving(true);
    setRemoveError(null);
    try {
      await api("DELETE", `/groups/${group.id}/shop-rules/${id}/`);
      setConfirm(null);
      await qc.invalidateQueries({ queryKey: ["shop-rules", group.id] });
    } catch (e) {
      setRemoveError({ id, text: e instanceof ApiError ? e.detail || e.code : "Could not delete" });
    } finally {
      setRemoving(false);
    }
  };
  return (
    <div className="space-y-2">
      <h2 className="font-heading text-lg font-semibold">Shop rules</h2>
      {rules.isSuccess && adding.length === 0 && <p className="text-sm text-muted">None yet. Tick "Remember for this shop" when you review a bank file.</p>}
      <ul className="space-y-2">
        {adding.map((r) => (
          <li key={r.id} data-testid="shop-rule" className="space-y-2">
            <div className="flex flex-wrap items-center gap-2">
              <span className="min-w-0 flex-1 break-words">
                <span className="font-medium">{r.match_text}</span> → {r.category_name} · {splitLabel(r.preset, r.params as Params, group.my_member_id ?? 0, memberIds)}
                {endedNamed(group, r.params) && <span className="block break-words text-xs text-muted">{restsText(endedNamed(group, r.params) ?? "")}</span>}
                {r.last_used_at && <span className="block text-xs text-muted">last used {dateInZone(r.last_used_at, zone)}</span>}
              </span>
              <button type="button" className="min-h-11 px-2 text-primary" onClick={() => setEditing(r.id)}>
                Edit
              </button>
              <button type="button" className="min-h-11 px-2 text-danger" onClick={() => setConfirm(r.id)}>
                Delete
              </button>
            </div>
            {confirm === r.id && (
              <div role="alertdialog" aria-label="Confirm delete" className="flex items-center justify-between gap-2 rounded-md bg-danger-soft p-2 text-sm">
                <span>Delete the rule for {r.match_text}?</span>
                <span className="flex gap-2">
                  <button type="button" className="min-h-11 px-2" onClick={() => setConfirm(null)}>
                    Keep
                  </button>
                  <button type="button" disabled={removing} className="min-h-11 px-2 font-semibold text-danger disabled:opacity-50" onClick={() => void remove(r.id)}>
                    Delete it
                  </button>
                </span>
              </div>
            )}
            {removeError?.id === r.id && (
              <p role="alert" className="break-words text-sm text-danger">
                Could not delete: {removeError.text}
              </p>
            )}
            {editing === r.id && <RuleEditor group={group} rule={r} tree={tree.data} onClose={() => setEditing(null)} />}
          </li>
        ))}
      </ul>
      <AlwaysSkipped group={group} rules={rules.data} />
      <LearnedShops group={group} />
    </div>
  );
}

/** What the review list learned by itself (030): Forget, or turn it into an explicit rule. */
function LearnedShops({ group }: { group: GroupDetail }) {
  const qc = useQueryClient();
  const learned = useQuery({ queryKey: ["merchants", group.id], queryFn: () => api<MerchantMemory[]>("GET", `/groups/${group.id}/merchants/`) });
  const [confirm, setConfirm] = useState<number | null>(null);
  const [errors, setErrors] = useState<Record<number, string>>({});
  const [running, setRunning] = useState<number | null>(null);
  if (learned.isError) return <LoadFailure label="learned shops" error={learned.error} retrying={learned.isFetching} onRetry={() => void learned.refetch()} />;
  if (!learned.data) return <LoadingBlock label="learned shops" />;
  const refresh = () => Promise.all([qc.invalidateQueries({ queryKey: ["merchants", group.id] }), qc.invalidateQueries({ queryKey: ["shop-rules", group.id] })]);
  const run = async (id: number, call: () => Promise<unknown>) => {
    setErrors((e) => ({ ...e, [id]: "" }));
    setRunning(id);
    try {
      await call();
      setConfirm(null);
      await refresh();
    } catch (e) {
      setErrors((x) => ({ ...x, [id]: e instanceof ApiError ? e.detail || e.code : "Something went wrong" }));
    } finally {
      setRunning(null);
    }
  };
  return (
    <div className="space-y-2 pt-2">
      <h3 className="font-heading text-md font-semibold">Learned shops</h3>
      {learned.isSuccess && learned.data.length === 0 && <p className="text-sm text-muted">Nothing learned yet. Every Shared or Personal choice in a bank review is remembered here.</p>}
      <ul className="space-y-2">
        {learned.data.map((m) => (
          <li key={m.id} data-testid="learned-shop" className="space-y-2">
            <div className="flex flex-wrap items-center gap-2">
              <span className="min-w-0 flex-1 break-words">
                <span className="font-medium">{m.description}</span> → {m.category_name}
                <span className="block text-xs text-muted">
                  {m.merchant_key} · used {m.times_used}×
                </span>
              </span>
              <button type="button" disabled={running === m.id} className="min-h-11 px-2 text-primary disabled:opacity-50" onClick={() => void run(m.id, () => api("POST", `/groups/${group.id}/merchants/${m.id}/make-rule`))}>
                Make it a rule
              </button>
              <button type="button" className="min-h-11 px-2 text-danger" onClick={() => setConfirm(m.id)}>
                Forget
              </button>
            </div>
            {confirm === m.id && (
              <div role="alertdialog" aria-label="Confirm forget" className="flex items-center justify-between gap-2 rounded-md bg-danger-soft p-2 text-sm">
                <span>Forget {m.description}?</span>
                <span className="flex gap-2">
                  <button type="button" className="min-h-11 px-2" onClick={() => setConfirm(null)}>
                    Keep
                  </button>
                  <button type="button" disabled={running === m.id} className="min-h-11 px-2 font-semibold text-danger disabled:opacity-50" onClick={() => void run(m.id, () => api("DELETE", `/groups/${group.id}/merchants/${m.id}/`))}>
                    Forget it
                  </button>
                </span>
              </div>
            )}
            {errors[m.id] && (
              <p role="alert" className="break-words text-sm text-danger">
                {errors[m.id]}
              </p>
            )}
          </li>
        ))}
      </ul>
    </div>
  );
}
