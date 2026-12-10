import type { CategoryNode } from "../api";
import { categoryStyle, filterLeafOptions, firstLeaf, isChildless, isPickableLeaf, labelMap, leafOptions, mergeLines, pickableLeafNamed, pickerTree, restorable, shownTree, type MergeSummary } from "./categories";

const leaf = (id: number, name: string, over: Partial<CategoryNode> = {}) => ({ id, name, own: false, archived: false, hidden: false, foreign: false, icon: "", color: "", ...over }) as CategoryNode;
const node = (id: number, name: string, children: CategoryNode[], over: Partial<CategoryNode> = {}) => ({ ...leaf(id, name, over), children }) as CategoryNode;

const TREE: CategoryNode[] = [
  node(1, "Food and drink", [leaf(2, "Groceries"), leaf(3, "Liquor", { hidden: true }), leaf(4, "Bakery", { own: true })]),
  node(10, "Pets", [leaf(11, "Vet", { own: true }), leaf(12, "Old", { own: true, archived: true })], { own: true, icon: "paw", color: "cat-3" }),
  node(20, "Garden", [leaf(21, "Seeds", { foreign: true })], { foreign: true }),
  node(30, "Uncategorized", [leaf(31, "General")]),
];

test("test_picker_drops_archived_hidden_and_foreign_categories", () => {
  expect(leafOptions(TREE).map((o) => o.label)).toEqual(["Food and drink › Groceries", "Food and drink › Bakery", "Pets › Vet", "Uncategorized › General"]);
});

test("test_picker_keeps_the_current_value_of_an_edit", () => {
  expect(leafOptions(TREE, 12).map((o) => o.id)).toContain(12);
  expect(leafOptions(TREE, 21).map((o) => o.id)).toContain(21);
  expect(pickerTree(TREE, 21).map((p) => p.name)).toContain("Garden");
});

test("test_labels_cover_archived_hidden_and_foreign", () => {
  const labels = labelMap(TREE);
  expect(labels.get(12)).toBe("Pets › Old");
  expect(labels.get(3)).toBe("Food and drink › Liquor");
  expect(labels.get(21)).toBe("Garden › Seeds");
  expect(labels.get(10)).toBe("Pets");
});

test("test_filter_offers_archived_ones_marked", () => {
  const labels = filterLeafOptions(TREE).map((o) => o.label);
  expect(labels).toContain("Pets › Old (archived)");
  expect(labels).toContain("Food and drink › Liquor (archived)");
  expect(labels).toContain("Pets › Vet");
});

test("test_form_defaults_pick_only_pickable_leaves", () => {
  expect(pickableLeafNamed(TREE, "General")).toBe(31);
  expect(pickableLeafNamed(TREE, "Liquor")).toBeUndefined();
  expect(firstLeaf(TREE)).toBe(2);
  expect(isPickableLeaf(TREE, 12)).toBe(false);
  expect(isPickableLeaf(TREE, 11)).toBe(true);
});

test("test_style_own_then_parent_then_name_icon", () => {
  expect(categoryStyle(TREE, 11)).toEqual({ icon: "paw", tile: "bg-category-3" });
  expect(categoryStyle(TREE, 2)).toEqual({ icon: "food", tile: null });
  expect(categoryStyle(TREE, 31)).toEqual({ icon: "tag", tile: null });
  expect(categoryStyle(TREE, 999)).toEqual({ icon: "tag", tile: null });
});

test("test_settings_tree_and_restore_list", () => {
  expect(shownTree(TREE).map((p) => [p.name, p.children.map((k) => k.name)])).toEqual([
    ["Food and drink", ["Groceries", "Bakery"]],
    ["Pets", ["Vet"]],
    ["Uncategorized", ["General"]],
  ]);
  expect(restorable(TREE).map((r) => [r.parent, r.node.name])).toEqual([
    ["Food and drink", "Liquor"],
    ["Pets", "Old"],
  ]);
  expect(isChildless(TREE, 10)).toBe(false);
  expect(isChildless([node(40, "Empty", [])], 40)).toBe(true);
});

test("test_merge_lines_name_left_out_groups_before_confirm", () => {
  const p: MergeSummary = {
    expenses: 3,
    rules: 1,
    shop_rules: 0,
    memories: 2,
    defaults: 0,
    budget: "move",
    left_out: [{ group_id: 9, name: "Rome trip", expenses: 4, shared_with: ["Bob"] }],
    source_after: "hidden",
  };
  expect(mergeLines(p, "Home › Pets", "Pets › Vet")).toEqual([
    "Move 3 expenses from Home › Pets to Pets › Vet?",
    "Also moves 1 recurring rule, 2 learned shops.",
    "The budget on Home › Pets moves to Pets › Vet.",
    "Not changed: Rome trip, 4 expenses (shared with Bob). They stay on Home › Pets, which will be hidden.",
    "Home › Pets is then hidden for your household.",
  ]);
  expect(mergeLines({ ...p, expenses: 1, rules: 0, memories: 0, budget: "drop", left_out: [], source_after: "archived" }, "A", "B")).toEqual([
    "Move 1 expense from A to B?",
    "The budget on A is removed; B keeps its own budget.",
    "A is then archived.",
  ]);
});
