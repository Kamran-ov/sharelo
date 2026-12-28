import type { CategoryNode, Described } from "../api";
import { plainSplit, resolveLayers, splitFromPreset, touch, type Copied, type LayerContext, type Layers } from "./formLayers";
import { isChosen, whoHowButtons, whoHowSentence, type WhoHowGroup } from "./whoHow";

const tree = [
  { id: 10, name: "Food and drink", children: [{ id: 11, name: "Dining out" }, { id: 12, name: "Groceries" }] },
  { id: 20, name: "Uncategorized", children: [{ id: 21, name: "General" }] },
] as unknown as CategoryNode[];

const SEVENTY = { preset: "percentage", params: { basis_points: { "1": 7000, "2": 3000 } } } as Described["split"];
const mercato: Described = { description: "Mercato", category: 12, split: SEVENTY, payer: 1, last_date: "2026-10-01" };
const start = { date: "2026-12-25", payerId: 1 };
const layers = (over: Partial<Layers> = {}): Layers => ({ hand: {}, line: {}, copied: null, start, ...over });
const ctx = (over: Partial<LayerContext> = {}): LayerContext => ({ currency: "EUR", memberIds: [1, 2], tree, defaults: {}, lastCategory: null, suggestion: undefined, ...over });
const typed = { line: { description: "mercato", amountText: "12.50" } };

const copy: Copied = { amountText: "9.00", currency: "USD", description: "Cab", payerId: 2, category: 11, split: { ...plainSplit([1, 2]), who: "personal", percent: 100 } };

test("test_each_field_takes_the_first_layer_that_has_it", () => {
  const all = resolveLayers(layers({ hand: { amountText: "1", currency: "GBP", description: "hand", date: "2026-01-01", payerId: 1, category: 21 }, line: { amountText: "2", currency: "EUR", description: "line", date: "2026-01-02" }, copied: copy }), ctx()).v;
  expect(all).toMatchObject({ amountText: "1", currency: "GBP", description: "hand", date: "2026-01-01", payerId: 1, category: 21 });
  const line = resolveLayers(layers({ line: { amountText: "2", currency: "EUR", description: "line", date: "2026-01-02" }, copied: copy }), ctx()).v;
  expect(line).toMatchObject({ amountText: "2", currency: "EUR", description: "line", date: "2026-01-02", payerId: 2 });
  const copied = resolveLayers(layers({ copied: copy }), ctx({ suggestion: { ...mercato, description: "Cab" } })).v;
  expect(copied).toMatchObject({ amountText: "9.00", currency: "USD", description: "Cab", date: "2026-12-25", payerId: 2, category: 11, who: "personal" });
  const fresh = resolveLayers(layers(), ctx()).v;
  expect(fresh).toMatchObject({ amountText: "", currency: "EUR", description: "", date: "2026-12-25", payerId: 1, category: 21, who: "half", mode: "none" });
  expect(resolveLayers(layers(), ctx({ lastCategory: 11 })).v.category).toBe(11);
});

test("test_a_suggestion_fills_category_and_split_but_never_the_payer", () => {
  const r = resolveLayers(layers(typed), ctx({ suggestion: { ...mercato, payer: 2 } }));
  expect(r.v).toMatchObject({ category: 12, who: "custom", percent: 70, payerId: 1 });
  expect([r.fromLastTime, r.splitLost]).toEqual([{ category: true, split: true }, false]);
});

test("test_a_category_by_hand_switches_the_suggestion_off", () => {
  const defaults = { "11": { preset: "personal", params: {} } };
  const r = resolveLayers(layers({ ...typed, hand: { category: 11 } }), ctx({ suggestion: mercato, defaults }));
  expect(r.v).toMatchObject({ category: 11, who: "personal" });
  expect(r.fromLastTime).toEqual({ category: false, split: false });
});

test("test_a_split_by_hand_survives_a_category_pick_and_a_suggestion", () => {
  const shown = resolveLayers(layers(), ctx()).v;
  let hand = touch({}, shown, { payerId: 1, who: "personal", mode: "none" });
  expect(resolveLayers(layers({ ...typed, hand }), ctx({ suggestion: mercato })).v).toMatchObject({ who: "personal", category: 12 });
  hand = touch(hand, shown, { category: 11 });
  expect(resolveLayers(layers({ ...typed, hand }), ctx({ suggestion: mercato })).v).toMatchObject({ who: "personal", category: 11 });
});

test("test_clearing_the_line_clears_only_what_the_line_had_set", () => {
  const hand = { date: "2026-12-01" };
  expect(resolveLayers(layers({ ...typed, hand }), ctx()).v).toMatchObject({ amountText: "12.50", description: "mercato", date: "2026-12-01" });
  expect(resolveLayers(layers({ hand }), ctx()).v).toMatchObject({ amountText: "", description: "", date: "2026-12-01" });
});

test("test_changing_the_payer_keeps_remembered_shares_with_the_people", () => {
  const r = resolveLayers(layers({ ...typed, hand: { payerId: 2 } }), ctx({ suggestion: mercato }));
  expect(r.v).toMatchObject({ payerId: 2, who: "custom", percent: 30 });
});

test("test_all_for_somebody_needs_the_same_payer_as_then", () => {
  const forBea = { ...mercato, split: { preset: "full_for_other", params: { other_id: 2 } } as Described["split"] };
  expect(resolveLayers(layers(typed), ctx({ suggestion: forBea })).v.who).toBe("all_other");
  const r = resolveLayers(layers({ ...typed, hand: { payerId: 2 } }), ctx({ suggestion: forBea }));
  expect([r.v.who, r.splitLost]).toEqual(["half", true]);
});

test("test_a_split_that_cannot_be_repeated_is_said_not_dropped", () => {
  const r = resolveLayers(layers(typed), ctx({ suggestion: { ...mercato, split: null } }));
  expect([r.v.who, r.splitLost, r.fromLastTime]).toEqual(["half", true, { category: true, split: false }]);
  expect(resolveLayers(layers(typed), ctx({ suggestion: { ...mercato, category: null } })).fromLastTime).toEqual({ category: false, split: true });
});

test("test_another_description_leaves_the_copied_category_and_split", () => {
  const r = resolveLayers(layers({ hand: { description: "Mercato" }, copied: copy }), ctx({ suggestion: mercato }));
  expect(r.v).toMatchObject({ category: 12, who: "custom", percent: 30, payerId: 2, amountText: "9.00" });
});

test("test_exact_cents_are_not_used_for_a_foreign_amount", () => {
  const exact = { ...plainSplit([1, 2]), mode: "exact" as const, exactTexts: { 1: "1.00", 2: "8.00" } };
  expect(resolveLayers(layers({ copied: { ...copy, currency: "EUR", split: exact } }), ctx()).v.mode).toBe("exact");
  const r = resolveLayers(layers({ copied: { ...copy, split: exact } }), ctx());
  expect([r.v.mode, r.v.who, r.splitLost]).toEqual(["none", "half", true]);
});

test("test_presets_the_form_can_and_cannot_say", () => {
  const p = (preset: string, params: unknown, ids = [1, 2, 3]) => splitFromPreset({ preset, params } as Described["split"], 1, ids);
  expect(p("equal", {})).toMatchObject({ who: "equal" });
  expect(p("equal", {}, [1, 2])).toMatchObject({ who: "half" });
  expect(p("shares", { shares: { "1": 2, "2": 1, "3": 1 } })).toMatchObject({ mode: "shares", sharesTexts: { 1: "2", 2: "1", 3: "1" } });
  expect(p("shares", { shares: { "1": 1, "3": 1 } })).toMatchObject({ mode: "subset", subset: [1, 3] });
  expect(p("shares", { shares: { "1": 2, "3": 1 } })).toBeNull();
  expect(p("percentage", { basis_points: { "1": 7000, "2": 3000 } })).toBeNull();
  expect(p("exact", { cents: { "1": 5 } })).toBeNull();
});

// ---- who and how ----

const people = (...names: string[]): WhoHowGroup => ({ my_member_id: 1, is_solo: names.length === 1, members: names.map((n, i) => ({ id: i + 1, display_name: n })) });
const TWO = people("Ann", "Bea");
const v = (over: object) => ({ payerId: 1, ...plainSplit([1, 2]), who: "half" as const, ...over });

test("test_five_buttons_for_two_two_for_more_none_for_one", () => {
  expect(whoHowButtons(TWO).map((b) => b.label)).toEqual(["Split equally", "Only me", "Only Bea", "I paid all for Bea", "Bea paid, split"]);
  expect(whoHowButtons(people("Ann", "Bea", "Cid")).map((b) => [b.label, b.who])).toEqual([["Split equally", "equal"], ["Only me", "personal"]]);
  expect(whoHowButtons(people("Ann"))).toEqual([]);
  // For Bea the same group reads from her side.
  expect(whoHowButtons({ ...TWO, my_member_id: 2 }).map((b) => b.label)).toEqual(["Split equally", "Only me", "Only Ann", "I paid all for Ann", "Ann paid, split"]);
});

test.each([
  [{}, "Split equally", "You paid · split equally"],
  [{ who: "personal" }, "Only me", "You paid · only for you"],
  [{ who: "personal", payerId: 2 }, "Only Bea", "Bea paid · only for Bea"],
  [{ who: "all_other" }, "I paid all for Bea", "You paid · all for Bea"],
  [{ payerId: 2 }, "Bea paid, split", "Bea paid · split equally"],
  [{ who: "all_other", payerId: 2 }, null, "Bea paid · all for you"],
  [{ who: "custom", percent: 70 }, null, "You paid · Me 70%, Bea 30%"],
  [{ who: "custom", percent: 70, payerId: 2 }, null, "Bea paid · Bea 70%, Me 30%"],
  [{ mode: "exact" }, null, "You paid · exact amounts"],
  [{ mode: "shares" }, null, "You paid · by shares"],
  [{ mode: "subset", subset: [1, 2] }, null, "You paid · split equally among you, Bea"],
  [{ who: null }, null, "You paid · custom split"],
])("test_lit_button_and_sentence_%#", (over, lit, sentence) => {
  const chosen = v(over) as Parameters<typeof isChosen>[1];
  expect(whoHowButtons(TWO).filter((b) => isChosen(b, chosen)).map((b) => b.label)).toEqual(lit ? [lit] : []);
  expect(whoHowSentence(chosen, TWO)).toBe(sentence);
});
