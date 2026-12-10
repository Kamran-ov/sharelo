import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";

import { api, ApiError, type CategoryLeaf, type CategoryNode, type MergePreview, type MergeResult } from "../api";
import { useMe } from "../auth";
import Dialog from "../desktop/ui/Dialog";
import {
  CATEGORY_COLORS,
  CATEGORY_ICONS,
  COLOR_CLASS,
  categoryStyle,
  isChildless,
  labelMap,
  leafOptions,
  mergeLines,
  restorable,
  shownTree,
  useCategories,
  type CategoryColor,
} from "../lib/categories";
import Icon, { type IconName } from "./Icon";
import { Button, Card, ErrorText, IconTile, INPUT, QueryState } from "./ui";

const errorText = (e: unknown) => (e instanceof ApiError ? e.detail || e.code : "Could not save; try again.");
const LINK = "min-h-11 px-2 text-sm font-medium text-primary underline disabled:opacity-50";

type Editing = { mode: "add"; parent: CategoryNode | null } | { mode: "edit"; node: CategoryLeaf };

/**
 * Settings → Categories (058): the household's tree (defaults and own ones together, own marked
 * "yours"), add level 1 / level 2, rename + icon + colour for own ones, archive own / hide
 * defaults, restore, and "Move expenses to…" (merge). The same component on phone and desktop.
 */
export default function CategoriesManager() {
  const { data: me } = useMe();
  const tree = useCategories(null);
  const qc = useQueryClient();
  const [editing, setEditing] = useState<Editing | null>(null);
  const [merging, setMerging] = useState<CategoryLeaf | null>(null);
  const [error, setError] = useState<string | null>(null);
  const refresh = () => qc.invalidateQueries({ queryKey: ["categories"] });
  const patch = useMutation({
    mutationFn: ({ id, body }: { id: number; body: Record<string, unknown> }) => api("PATCH", `/categories/${id}/`, body),
    onSuccess: () => {
      setError(null);
      return refresh();
    },
    onError: (e) => setError(errorText(e)),
  });
  if (me?.profile && me.profile.main_group_id === null) {
    return (
      <Card className="space-y-2 p-4" data-testid="categories-no-main">
        <p>Your categories belong to your Home. Choose a main group (Home) in Account first; until then you can use the default categories.</p>
      </Card>
    );
  }
  return (
    <QueryState query={tree} label="your categories">
      {(data) => {
        const shown = shownTree(data);
        const restore = restorable(data);
        const labels = labelMap(data);
        const actions = (n: CategoryLeaf, level: 1 | 2, childless: boolean) => (
          <span className="ml-auto flex flex-wrap items-center justify-end gap-x-1">
            {level === 1 && (
              <button type="button" className={LINK} data-testid={`category-add-child-${n.id}`} onClick={() => setEditing({ mode: "add", parent: n as CategoryNode })}>
                Add sub-category
              </button>
            )}
            {n.own && (
              <button type="button" className={LINK} data-testid={`category-edit-${n.id}`} onClick={() => setEditing({ mode: "edit", node: n })}>
                Edit
              </button>
            )}
            {childless && (
              <button type="button" className={LINK} data-testid={`category-merge-${n.id}`} onClick={() => setMerging(n)}>
                Move expenses to…
              </button>
            )}
            <button
              type="button"
              className={LINK}
              disabled={patch.isPending}
              data-testid={n.own ? `category-archive-${n.id}` : `category-hide-${n.id}`}
              onClick={() => patch.mutate({ id: n.id, body: n.own ? { archived: true } : { hidden: true } })}
            >
              {n.own ? "Archive" : "Hide"}
            </button>
          </span>
        );
        const row = (n: CategoryLeaf, level: 1 | 2, childless: boolean) => {
          const style = categoryStyle(data, n.id);
          return (
            <div className="flex min-w-0 flex-wrap items-center gap-3 px-4 py-3" data-testid={`category-row-${n.id}`}>
              {level === 1 ? <IconTile name={style.icon} tile={style.tile} /> : <span className="w-10 shrink-0" aria-hidden />}
              {/* min width: on a phone the actions wrap under the name instead of squeezing it */}
              <span className="min-w-[9rem] flex-1 break-words font-medium">
                {n.name}
                {n.own && <span className="ml-2 rounded-pill bg-sunken px-2 py-0.5 text-xs text-muted">yours</span>}
              </span>
              {actions(n, level, childless)}
            </div>
          );
        };
        return (
          <div className="space-y-3" data-testid="categories-manager">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="text-sm text-muted">Shared with everyone whose Home is your main group. Default categories can be hidden, not renamed.</p>
              <Button variant="primary" data-testid="category-add" onClick={() => setEditing({ mode: "add", parent: null })}>
                Add a category
              </Button>
            </div>
            {error && <ErrorText>{error}</ErrorText>}
            {editing && <CategoryForm editing={editing} onDone={() => setEditing(null)} />}
            <ul className="overflow-hidden rounded-card border border-line bg-card" aria-label="Categories">
              {shown.map((p) => (
                <li key={p.id} className="border-b border-line-subtle last:border-b-0">
                  {row(p, 1, isChildless(data, p.id))}
                  {p.children.length > 0 && (
                    <ul aria-label={`${p.name} sub-categories`}>
                      {p.children.map((k) => (
                        <li key={k.id} className="border-t border-line-subtle">
                          {row(k, 2, true)}
                        </li>
                      ))}
                    </ul>
                  )}
                </li>
              ))}
            </ul>
            {restore.length > 0 && (
              <details className="rounded-card border border-line bg-card" data-testid="categories-archived">
                <summary className="min-h-11 cursor-pointer content-center px-4 font-medium">Archived and hidden ({restore.length})</summary>
                <ul>
                  {restore.map(({ node, parent }) => (
                    <li key={node.id} className="flex flex-wrap items-center gap-2 border-t border-line-subtle px-4 py-2">
                      <span className="min-w-0 flex-1 break-words">{parent ? `${parent} › ${node.name}` : node.name}</span>
                      <span className="text-sm text-muted">{node.own ? "archived" : "hidden"}</span>
                      <button
                        type="button"
                        className={LINK}
                        data-testid={`category-restore-${node.id}`}
                        disabled={patch.isPending}
                        onClick={() => patch.mutate({ id: node.id, body: node.own ? { archived: false } : { hidden: false } })}
                      >
                        Restore
                      </button>
                    </li>
                  ))}
                </ul>
              </details>
            )}
            {merging && <MergeDialog tree={data} source={merging} sourceLabel={labels.get(merging.id) ?? merging.name} onClose={() => setMerging(null)} />}
          </div>
        );
      }}
    </QueryState>
  );
}

function CategoryForm({ editing, onDone }: { editing: Editing; onDone: () => void }) {
  const qc = useQueryClient();
  const node = editing.mode === "edit" ? editing.node : null;
  const parent = editing.mode === "add" ? editing.parent : null;
  const level1 = editing.mode === "add" ? parent === null : true;
  const [name, setName] = useState(node?.name ?? "");
  const [icon, setIcon] = useState<string>(node?.icon ?? (level1 && editing.mode === "add" ? "tag" : ""));
  const [color, setColor] = useState<string>(node?.color ?? (level1 && editing.mode === "add" ? "cat-1" : ""));
  const save = useMutation({
    mutationFn: () =>
      editing.mode === "add"
        ? api("POST", "/categories/", { name, ...(parent ? { parent: parent.id } : {}), icon, color })
        : api("PATCH", `/categories/${editing.node.id}/`, { name, icon, color }),
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey: ["categories"] });
      onDone();
    },
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    save.mutate();
  };
  const title = editing.mode === "edit" ? `Edit ${editing.node.name}` : parent ? `New sub-category of ${parent.name}` : "New category";
  return (
    <form className="space-y-3 rounded-card border border-line bg-card p-4" aria-label={title} onSubmit={submit} data-testid="category-form">
      <h3 className="font-heading font-semibold">{title}</h3>
      <label className="block space-y-1">
        <span className="text-sm text-muted">Name</span>
        <input className={INPUT} value={name} maxLength={60} required onChange={(e) => setName(e.target.value)} data-testid="category-name" autoFocus />
      </label>
      <fieldset className="space-y-1">
        <legend className="text-sm text-muted">Icon{level1 ? "" : " (optional: the parent's otherwise)"}</legend>
        <div className="flex flex-wrap gap-1" role="radiogroup" aria-label="Icon">
          {!level1 && <Swatch selected={icon === ""} label="Same as the parent" onClick={() => setIcon("")}>—</Swatch>}
          {CATEGORY_ICONS.map((i) => (
            <Swatch key={i} selected={icon === i} label={i} onClick={() => setIcon(i)}>
              <Icon name={i as IconName} size={18} />
            </Swatch>
          ))}
        </div>
      </fieldset>
      <fieldset className="space-y-1">
        <legend className="text-sm text-muted">Colour</legend>
        <div className="flex flex-wrap gap-1" role="radiogroup" aria-label="Colour">
          {!level1 && <Swatch selected={color === ""} label="Same as the parent" onClick={() => setColor("")}>—</Swatch>}
          {CATEGORY_COLORS.map((c) => (
            <Swatch key={c} selected={color === c} label={`Colour ${c.slice(4)}`} tile={COLOR_CLASS[c as CategoryColor]} onClick={() => setColor(c)} />
          ))}
        </div>
      </fieldset>
      {save.isError && <ErrorText>{errorText(save.error)}</ErrorText>}
      <div className="flex justify-end gap-2">
        <Button onClick={onDone}>Cancel</Button>
        <Button variant="primary" type="submit" disabled={save.isPending || !name.trim()} data-testid="category-save">
          {save.isPending ? "Saving…" : "Save"}
        </Button>
      </div>
    </form>
  );
}

function Swatch({ selected, label, tile, onClick, children }: { selected: boolean; label: string; tile?: string; onClick: () => void; children?: React.ReactNode }) {
  return (
    <button
      type="button"
      role="radio"
      aria-checked={selected}
      aria-label={label}
      title={label}
      className={`flex size-11 items-center justify-center rounded-md border-2 ${selected ? "border-primary" : "border-line"} ${tile ?? "bg-card"}`}
      onClick={onClick}
    >
      {children}
    </button>
  );
}

function MergeDialog({ tree, source, sourceLabel, onClose }: { tree: CategoryNode[]; source: CategoryLeaf; sourceLabel: string; onClose: () => void }) {
  const qc = useQueryClient();
  const options = leafOptions(tree).filter((o) => o.id !== source.id);
  const [into, setInto] = useState<number | null>(null);
  const preview = useQuery({
    queryKey: ["category-merge", source.id, into],
    queryFn: () => api<MergePreview>("GET", `/categories/${source.id}/merge/?into=${into}`),
    enabled: into !== null,
  });
  const run = useMutation({
    mutationFn: () => api<MergeResult>("POST", `/categories/${source.id}/merge/`, { into, expected_expenses: preview.data?.expenses ?? 0 }),
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey: ["categories"] });
      await qc.invalidateQueries({ queryKey: ["expenses"] });
      onClose();
    },
    // 409 merge_preview_stale: someone added or moved rows; show the new count before asking again.
    onError: (e) => {
      if (e instanceof ApiError && e.code === "merge_preview_stale") void preview.refetch();
    },
  });
  const target = options.find((o) => o.id === into)?.label ?? "";
  return (
    <Dialog
      title={`Move expenses from ${sourceLabel}`}
      confirmLabel={preview.data ? `Move ${preview.data.expenses}` : "Move"}
      busy={run.isPending || preview.isFetching || into === null || !preview.data}
      onConfirm={() => run.mutate()}
      onCancel={onClose}
    >
      <div className="space-y-3" data-testid="merge-dialog">
        <label className="block space-y-1">
          <span className="text-sm text-muted">Move into</span>
          <select className={INPUT} value={into ?? ""} data-testid="merge-target" onChange={(e) => setInto(e.target.value ? Number(e.target.value) : null)}>
            <option value="">Pick a sub-category</option>
            {options.map((o) => (
              <option key={o.id} value={o.id}>
                {o.label}
              </option>
            ))}
          </select>
        </label>
        {preview.isError && <ErrorText>{errorText(preview.error)}</ErrorText>}
        {preview.data && (
          <ul className="space-y-1 text-sm" data-testid="merge-summary">
            {mergeLines(preview.data, sourceLabel, target).map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
        )}
        {run.isError && <ErrorText>{run.error instanceof ApiError && run.error.code === "merge_preview_stale" ? "The count changed; check the new number and confirm again." : errorText(run.error)}</ErrorText>}
      </div>
    </Dialog>
  );
}
