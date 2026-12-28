// Ticket 076: who a new split is between, in every form.
import { buildCreateBody, buildPatchBody, exactSum, type FormValues } from "./expenseBody";
import { splitFromPreset } from "./formLayers";
import { splitLabel } from "./bankImport";
import { whoFromDefault } from "./presets";
import { splitText, whoOfRule } from "./ruleBody";
import { endedNamed, endedOthers, sharingIds, splitGroup } from "./sharing";
import { whoHowButtons, whoHowSentence } from "./whoHow";
import { makeGroup, row, tree } from "../desktop/testkit";
import type { GroupDetail } from "../api";
import { copyOfRow, editValues } from "../pages/expenseForm";

const person = (id: number, display_name: string, status = "joined") => ({ id, display_name, status, profile_id: id, is_guest: false });
const flat = (eve = "ended") => makeGroup({ members: [person(1, "Ann"), person(2, "Bea"), person(3, "Eve", eve)] as unknown as GroupDetail["members"] });
const three = row({
  amount_cents: 900,
  payers: [{ member: 1, paid_cents: 900 }] as never,
  splits: [1, 2, 3].map((member) => ({ member, owed_cents: 300 })) as never,
});
const form = (over: Partial<FormValues>): FormValues => ({
  amountText: "10",
  currency: "EUR",
  manualRate: "",
  description: "Bill",
  category: 21,
  date: "2026-10-01",
  payerId: 1,
  who: "half",
  percent: 50,
  mode: "none",
  exactTexts: {},
  sharesTexts: {},
  subset: [],
  ...over,
});

test("test_a_person_without_access_shares_nothing_new_and_is_still_a_name", () => {
  const g = splitGroup(flat());
  expect(sharingIds(flat())).toEqual([1, 2]);
  expect(endedOthers(g).map((m) => m.display_name)).toEqual(["Eve"]);
  expect(whoHowButtons(g).map((b) => b.label)).toEqual(["Split equally", "Only me", "Only Bea", "I paid all for Bea", "Bea paid, split"]);
  expect(whoHowSentence(form({ payerId: 3, who: "equal" }), g)).toBe("Eve paid · split equally");
  // Everybody has access: the form of three people, as before.
  expect(whoHowButtons(splitGroup(flat("joined"))).map((b) => b.label)).toEqual(["Split equally", "Only me"]);
  expect(endedOthers(splitGroup(flat("joined")))).toEqual([]);
});

test("test_an_old_expense_keeps_its_people_in_the_form", () => {
  const initial = editValues(flat(), three);
  expect([initial.who, initial.mode]).toEqual(["equal", "none"]);
  const g = splitGroup(flat(), three);
  expect(buildPatchBody({ ...initial, amountText: "12" }, initial, g)).toMatchObject({ amount_cents: 1200, preset: "equal" });
  // An old expense she was not in is between the two.
  const two = row({ amount_cents: 900, splits: [1, 2].map((member) => ({ member, owed_cents: 450 })) as never, payers: [{ member: 1, paid_cents: 900 }] as never });
  expect(editValues(flat(), two).who).toBe("half");
});

test("test_add_again_copies_an_old_expense_for_those_who_share_now", () => {
  const again = (over: object, eve = "ended") => copyOfRow(flat(eve), row({ ...three, ...over } as never), tree);
  expect(again({}).split).toMatchObject({ who: "half", mode: "none", subset: [1, 2] });
  expect(again({}, "joined").split).toMatchObject({ who: "equal", subset: [1, 2, 3] });
  // All of it hers, or paid by her: that split says nothing without her, and I pay.
  expect(again({ splits: [{ member: 3, owed_cents: 900 }] }).split).toBeNull();
  const paidByEve = again({ payers: [{ member: 3, paid_cents: 900 }] });
  expect([paidByEve.payerId, paidByEve.split?.who]).toEqual([1, "half"]);
});

test("test_a_late_bill_names_her_only_when_a_number_was_typed", () => {
  const g = splitGroup(flat());
  const exact = form({ who: null, mode: "exact", exactTexts: { 1: "7", 2: "0", 3: "3" } });
  expect(buildCreateBody(exact, g, null).params).toEqual({ cents: { 1: 700, 2: 0, 3: 300 } });
  expect(exactSum(exact, g)).toBe(1000);
  expect(buildCreateBody(form({ who: null, mode: "exact", exactTexts: { 1: "7", 2: "3", 3: "" } }), g, null).params).toEqual({ cents: { 1: 700, 2: 300 } });
  expect(buildCreateBody(form({ who: null, mode: "shares", sharesTexts: { 1: "1", 2: "1" } }), g, null).params).toEqual({ shares: { 1: 1, 2: 1 } });
});

describe("a stored split that names her rests", () => {
  const hers = { basis_points: { "1": 6000, "3": 4000 } };
  const beas = { basis_points: { "1": 6000, "2": 4000 } };
  test("test_category_default", () => {
    const read = (params: Record<string, unknown>) => whoFromDefault({ preset: "percentage", params }, 2, 1, [1, 2]);
    expect(read(hers)).toEqual({ who: "half", percent: 50 });
    expect(read(beas)).toEqual({ who: "custom", percent: 60 });
  });
  test("test_last_time", () => {
    expect(splitFromPreset({ preset: "percentage", params: hers } as never, 1, [1, 2])).toBeNull();
    expect(splitFromPreset({ preset: "percentage", params: beas } as never, 1, [1, 2])).toMatchObject({ who: "custom", percent: 60 });
  });
  test("test_rule_and_names", () => {
    const rule = { split_type: "percentage", payer: 1 };
    expect(whoOfRule({ ...rule, split_params: hers }, 2, [1, 2])).toBeNull();
    expect(whoOfRule({ ...rule, split_params: beas }, 2, [1, 2])).toEqual({ who: "custom", percent: 60 });
    expect([endedNamed(flat(), hers), endedNamed(flat(), beas), endedNamed(flat(), { other_id: 3 })]).toEqual(["Eve", null, "Eve"]);
  });
});

test("test_an_equal_split_with_one_person_left_is_called_only_me", () => {
  expect([1, 2, 3].map((n) => splitLabel("equal", {}, 1, [1, 2, 3].slice(0, n)))).toEqual(["Only me", "50/50", "Equal (3)"]);
  expect([1, 2, 3].map((n) => splitText({ split_type: "equal", split_params: {}, payer: 1 }, n))).toEqual(["personal", "50/50", "equal"]);
});
