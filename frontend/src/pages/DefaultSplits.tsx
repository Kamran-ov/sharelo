import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { api, ApiError, type CategoryDefaults, type CategoryNode, type GroupDetail } from "../api";
import { LoadFailure, LoadingBlock } from "../components/ui";
import { choiceOf, defaultsBody, LABELS, type Choice } from "../lib/defaultSplits";
import { storedPercent } from "../lib/presets";
import { useCategories, pickerTree } from "../lib/categories";
import { endedNamed, restsText, sharingIds } from "../lib/sharing";

export default function DefaultSplits({ group }: { group: GroupDetail }) {
  const qc = useQueryClient();
  const tree = useCategories(group.id);
  const defaults = useQuery({ queryKey: ["defaults", group.id], queryFn: () => api<CategoryDefaults>("GET", `/groups/${group.id}/category-defaults/`) });
  const [saved, setSaved] = useState<number | null>(null);
  const [error, setError] = useState<{ category: number; text: string } | null>(null);
  const [saving, setSaving] = useState<number | null>(null);
  const me = group.my_member_id;
  if (me === null) return null;
  if (tree.isError || defaults.isError) {
    const failed = [tree, defaults].filter((q) => q.isError);
    return <LoadFailure label="default splits" error={failed[0].error} retrying={failed.some((q) => q.isFetching)} onRetry={() => failed.forEach((q) => void q.refetch())} />;
  }
  if (!tree.data || !defaults.data) return <LoadingBlock label="default splits" />;

  const save = async (category: number, choice: Choice, percent: number) => {
    const next = defaultsBody(defaults.data, category, choice, percent);
    setSaving(category);
    try {
      setError(null);
      await api("PUT", `/groups/${group.id}/category-defaults/`, next);
      await qc.invalidateQueries({ queryKey: ["defaults", group.id] });
      setSaved(category);
    } catch (e) {
      setError({ category, text: e instanceof ApiError ? e.detail || e.code : "Could not save" });
    } finally {
      setSaving(null);
    }
  };

  return (
    <div className="space-y-3">
      <h2 className="font-heading text-lg font-semibold">Default split per category</h2>
      {pickerTree(tree.data).map((parent) => (
        <div key={parent.id}>
          <h3 className="text-sm font-semibold text-muted">{parent.name}</h3>
          {parent.children.map((k) => {
            const current = defaults.data[String(k.id)];
            const twoOnly = sharingIds(group).length !== 2;
            // The sheet cannot honour these outside a 2-member group; keep them untouched instead of hiding them.
            const stored = choiceOf(current);
            const rests = endedNamed(group, current?.params);
            const choice = rests || (twoOnly && (stored === "custom" || stored === "all_other")) ? "kept" : stored;
            const percent = storedPercent(current?.params, me) ?? 50;
            return (
              <div key={k.id} className="flex flex-wrap items-center gap-2 py-1" data-testid={`default-${k.id}`}>
                <span className="min-w-0 flex-1 break-words">{k.name}</span>
                <select
                  aria-label={`Default split for ${parent.name} › ${k.name}`}
                  className="min-h-11 rounded-md border border-line bg-card px-2"
                  value={choice}
                  disabled={saving === k.id}
                  onChange={(e) => save(k.id, e.target.value as Choice, percent)}
                >
                  {LABELS.filter(([c]) => !(twoOnly && (c === "all_other" || c === "custom"))).map(([c, label]) => (
                    <option key={c} value={c}>
                      {label}
                    </option>
                  ))}
                  {choice === "kept" && <option value="kept">Other (kept)</option>}
                </select>
                {choice === "custom" && (
                  <input
                    type="number"
                    min={0}
                    max={100}
                    step={5}
                    aria-label={`Payer's percent for ${k.name}`}
                    className="min-h-11 w-20 rounded-md border border-line px-2 bg-card"
                    defaultValue={percent}
                    onBlur={(e) => save(k.id, "custom", Number(e.target.value))}
                  />
                )}
                {rests && <p className="w-full break-words text-xs text-muted">{restsText(rests)}</p>}
                {saved === k.id && <span className="text-xs text-primary">Saved</span>}
                {error?.category === k.id && (
                  <p role="alert" className="w-full break-words text-sm text-danger">
                    {error.text}
                  </p>
                )}
              </div>
            );
          })}
        </div>
      ))}
    </div>
  );
}
