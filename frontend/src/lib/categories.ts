// Household categories (058): the one place a category tree is turned into picker options, labels
// and tile styles. The server sends the household's whole tree, archived own categories, hidden
// defaults and (with ?group=) other households' categories that group uses, each flagged: labels
// need them all, pickers must offer none of them (guard: guard/category-pickers.test.ts).
import { useQuery } from "@tanstack/react-query";

import { api, type CategoryLeaf, type CategoryNode } from "../api";
import { categoryIcon, type IconName } from "../components/Icon";

export const categoriesKey = (groupId?: number | null) => ["categories", groupId ?? null] as const;

/** The household's tree; with a group, also the labels of every category that group's rows use. */
export function useCategories(groupId?: number | null, enabled = true) {
  return useQuery({
    queryKey: categoriesKey(groupId),
    queryFn: () => api<CategoryNode[]>("GET", groupId ? `/categories/?group=${groupId}` : "/categories/"),
    enabled,
  });
}

type Flagged = Pick<CategoryLeaf, "archived" | "hidden" | "foreign">;

/** Offered in a picker: not archived, not hidden for the household, not another household's. */
export const isPickable = (n: Flagged): boolean => !n.archived && !n.hidden && !n.foreign;

/**
 * The tree a picker offers: pickable level-1 nodes with their pickable children. `current` (the
 * value an edit already has) stays in even when it is no longer pickable, so the form shows it.
 */
export function pickerTree(tree: CategoryNode[], current?: number | null): CategoryNode[] {
  const out: CategoryNode[] = [];
  for (const p of tree) {
    const children = p.children.filter((k) => isPickable(k) || k.id === current);
    if (isPickable(p) || p.id === current || children.length > 0) out.push({ ...p, children });
  }
  return out;
}

export interface CategoryOption {
  id: number;
  label: string;
}

const label = (parent: { name: string }, child: { name: string }) => `${parent.name} › ${child.name}`;

/** Every level-2 option a picker offers, as "Parent › Child" in tree order. */
export function leafOptions(tree: CategoryNode[], current?: number | null): CategoryOption[] {
  return pickerTree(tree, current).flatMap((p) => p.children.map((k) => ({ id: k.id, label: label(p, k) })));
}

/** Labels for every node of the full tree (archived, hidden and foreign included). */
export function labelMap(tree: CategoryNode[]): Map<number, string> {
  const out = new Map<number, string>();
  for (const p of tree) {
    out.set(p.id, p.name);
    for (const k of p.children) out.set(k.id, label(p, k));
  }
  return out;
}

export const labelOf = (tree: CategoryNode[], id: number): string | undefined => labelMap(tree).get(id);

/** Child name and parent name by id, over the full tree (list rows show the child's name). */
export function nameMaps(tree: CategoryNode[]): { child: Map<number, string>; parent: Map<number, string> } {
  const child = new Map<number, string>();
  const parent = new Map<number, string>();
  for (const p of tree) {
    for (const k of p.children) {
      child.set(k.id, k.name);
      parent.set(k.id, p.name);
    }
  }
  return { child, parent };
}

/**
 * The tree a FILTER offers: everything the household can see, with archived and hidden ones
 * marked, because old expenses filed under them must stay findable.
 */
export function filterTree(tree: CategoryNode[]): CategoryNode[] {
  const mark = <T extends { name: string } & Flagged>(n: T): T =>
    n.archived || n.hidden ? { ...n, name: `${n.name} (archived)` } : n;
  return tree.filter((p) => !p.foreign || p.children.length > 0).map((p) => ({ ...mark(p), children: p.children.map(mark) }));
}

/** Every level-2 option a FILTER offers (`filterTree`), as "Parent › Child". */
export function filterLeafOptions(tree: CategoryNode[]): CategoryOption[] {
  return filterTree(tree).flatMap((p) => p.children.map((k) => ({ id: k.id, label: label(p, k) })));
}

/** The first pickable leaf named `name` (the add sheet's "General" fallback). */
export function pickableLeafNamed(tree: CategoryNode[], name: string): number | undefined {
  return pickerTree(tree).flatMap((p) => p.children).find((k) => k.name === name)?.id;
}

/** 093: where a shopping trip is filed: the default Food and drink › Groceries, unless this household hides it. Names of
 *  defaults change only by migration (058). */
export const groceryCategory = (tree: CategoryNode[]): number | undefined =>
  pickerTree(tree).find((p) => p.name === "Food and drink" && !p.own)?.children.find((k) => k.name === "Groceries" && !k.own)?.id;

/** True when `id` is a level-2 category a picker offers. */
export const isPickableLeaf = (tree: CategoryNode[], id: number | null | undefined): boolean =>
  id != null && pickerTree(tree).some((p) => p.children.some((k) => k.id === id));

/** The first pickable leaf of the tree, for a form with nothing else to preselect. */
export const firstLeaf = (tree: CategoryNode[]): number | undefined => pickerTree(tree).find((p) => p.children.length > 0)?.children[0]?.id;

export const CATEGORY_ICONS = ["tag", "cart", "food", "home", "car", "bolt", "ticket", "heart", "paw", "gift", "plane", "book"] as const satisfies readonly IconName[];
export const CATEGORY_COLORS = ["cat-1", "cat-2", "cat-3", "cat-4", "cat-5", "cat-6", "cat-7", "cat-8"] as const;
export type CategoryColor = (typeof CATEGORY_COLORS)[number];

/** Tile background class per colour token (`--category-N`, theme.css). */
export const COLOR_CLASS: Record<CategoryColor, string> = {
  "cat-1": "bg-category-1",
  "cat-2": "bg-category-2",
  "cat-3": "bg-category-3",
  "cat-4": "bg-category-4",
  "cat-5": "bg-category-5",
  "cat-6": "bg-category-6",
  "cat-7": "bg-category-7",
  "cat-8": "bg-category-8",
};

export interface CategoryStyle {
  icon: IconName;
  /** A `bg-category-N` class, or null for the neutral tile (defaults, unstyled own ones). */
  tile: string | null;
}

/** Own icon/colour, else the parent's, else the pre-058 icon from the parent's name. */
export function categoryStyle(tree: CategoryNode[], id: number | null | undefined): CategoryStyle {
  const parent = tree.find((p) => p.id === id || p.children.some((k) => k.id === id));
  const node = parent?.id === id ? parent : parent?.children.find((k) => k.id === id);
  const icon = (node?.icon || parent?.icon || categoryIcon(parent?.name)) as IconName;
  const color = (node?.color || parent?.color || "") as CategoryColor | "";
  return { icon, tile: color ? COLOR_CLASS[color] : null };
}

// ---- Settings → Categories (058) ----

export interface MergeSummary {
  expenses: number;
  rules: number;
  shop_rules: number;
  memories: number;
  defaults: number;
  budget: "move" | "drop" | "mixed" | null;
  left_out: { group_id: number; name: string; expenses: number; shared_with: string[] }[];
  source_after: "archived" | "hidden";
}

const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

/** The merge dialog's sentences, in order; the last ones say what stays on the old category. */
export function mergeLines(p: MergeSummary, from: string, to: string): string[] {
  const out = [`Move ${plural(p.expenses, "expense")} from ${from} to ${to}?`];
  const also = [
    p.rules ? plural(p.rules, "recurring rule") : "",
    p.shop_rules ? plural(p.shop_rules, "shop rule") : "",
    p.memories ? plural(p.memories, "learned shop") : "",
    p.defaults ? plural(p.defaults, "default split") : "",
  ].filter(Boolean);
  if (also.length) out.push(`Also moves ${also.join(", ")}.`);
  if (p.budget === "move") out.push(`The budget on ${from} moves to ${to}.`);
  if (p.budget === "drop") out.push(`The budget on ${from} is removed; ${to} keeps its own budget.`);
  if (p.budget === "mixed") out.push(`The budgets on ${from} move to ${to}, except where ${to} already has one like it: that one stays.`);
  for (const g of p.left_out) {
    out.push(`Not changed: ${g.name}, ${plural(g.expenses, "expense")} (shared with ${g.shared_with.join(", ")}). They stay on ${from}, which will be ${p.source_after}.`);
  }
  out.push(p.source_after === "archived" ? `${from} is then archived.` : `${from} is then hidden for your household.`);
  return out;
}

/** Level-1 nodes the household shows (not archived/hidden/foreign) with their shown children. */
export function shownTree(tree: CategoryNode[]): CategoryNode[] {
  return tree.filter((p) => isPickable(p)).map((p) => ({ ...p, children: p.children.filter(isPickable) }));
}

/** Archived own and hidden default categories, to restore: [node, parent name or null]. */
export function restorable(tree: CategoryNode[]): { node: CategoryLeaf; parent: string | null }[] {
  const out: { node: CategoryLeaf; parent: string | null }[] = [];
  for (const p of tree) {
    if (p.foreign) continue;
    const own = (n: CategoryLeaf, parentFlagged: boolean) => (n.own ? n.archived && !parentFlagged : n.hidden && !parentFlagged);
    const pFlag = p.archived || p.hidden;
    if (pFlag) out.push({ node: p, parent: null });
    for (const k of p.children) if (!k.foreign && own(k, pFlag)) out.push({ node: k, parent: p.name });
  }
  return out;
}

/** A level-1 node with no children at all (archived ones count): only such a node can be merged. */
export const isChildless = (tree: CategoryNode[], id: number): boolean => tree.find((p) => p.id === id)?.children.length === 0;
