import { describe, expect, it } from "vitest";

import {
  canGoToPreview,
  choiceFromSelect,
  chooseAll,
  choosablePeople,
  csvForm,
  importLine,
  initialMatches,
  isRememberedMatch,
  markersPayload,
  peoplePayload,
  personalValue,
  type Person,
  type PersonalRow,
} from "./splitwiseImport";

const plain = { suggested_profile_id: null, suggested_new: false, remembered: false };
const people: Person[] = [
  { name: "Alex", has_amounts: true, suggested_member_id: 7, ...plain },
  { name: "Sam", has_amounts: true, suggested_member_id: null, ...plain },
  { name: "Kim", has_amounts: false, suggested_member_id: null, ...plain },
];

describe("splitwise CSV import helpers", () => {
  it("pre-selects a remembered account or new person (050) and marks it remembered", () => {
    const bea: Person = { name: "Bea", has_amounts: true, suggested_member_id: null, suggested_profile_id: 40, suggested_new: false, remembered: true };
    const carl: Person = { name: "Carl", has_amounts: true, suggested_member_id: null, suggested_profile_id: null, suggested_new: true, remembered: true };
    expect(initialMatches([bea, carl])).toEqual({ Bea: { profile: 40 }, Carl: "new" });
    expect(isRememberedMatch(bea, { profile: 40 })).toBe(true);
    expect(isRememberedMatch(bea, "new")).toBe(false);
    expect(isRememberedMatch(people[0], 7)).toBe(false);
  });

  it("sends an account as {profile: id}", () => {
    expect(choiceFromSelect("p:40")).toEqual({ profile: 40 });
    expect(peoplePayload(people.slice(0, 1), { Alex: { profile: 40 } })).toEqual({ Alex: { profile: 40 } });
  });

  it("pre-selects exact name matches only, and leaves all-zero people out", () => {
    expect(initialMatches(people)).toEqual({ Alex: 7, Kim: "ignore" });
  });

  it("cannot go to the preview while a person with amounts is unmatched or left out", () => {
    expect(canGoToPreview(people, { Alex: 7, Kim: "ignore" })).toBe(false);
    expect(canGoToPreview(people, { Alex: 7, Sam: "ignore", Kim: "ignore" })).toBe(false);
    expect(canGoToPreview(people, { Alex: 7, Sam: "new", Kim: "ignore" })).toBe(true);
  });

  it("maps the choices to the API shape", () => {
    expect(peoplePayload(people, { Alex: 7, Sam: "new" })).toEqual({
      Alex: 7,
      Sam: "new",
      Kim: "ignore",
    });
    expect(choiceFromSelect("12")).toBe(12);
    expect(choiceFromSelect("new")).toBe("new");
    expect(choiceFromSelect("")).toBeUndefined();
  });

  it("builds the multipart body with optional fields only when set", () => {
    const file = new File(["x"], "home.csv");
    const form = csvForm(file, { people: { Alex: 7 }, acceptDeleted: true });
    expect(form.get("people")).toBe('{"Alex":7}');
    expect(form.get("accept_deleted")).toBe("true");
    expect(form.get("date_order")).toBeNull();
    expect(csvForm(file, {}).get("people")).toBeNull();
  });

  it("words the result line", () => {
    expect(importLine({ created_expenses: 4, created_payments: 1, skipped: 1 })).toBe("Imported 4 expenses and 1 payment; 1 skipped");
  });

  it("words the result line with personal expenses (045)", () => {
    expect(
      importLine({
        created_expenses: 66,
        created_payments: 1,
        skipped: 0,
        created_personal: 3,
      }),
    ).toBe("Imported 66 expenses, 1 payment and 3 personal expenses; 0 skipped");
    expect(
      importLine({
        created_expenses: 66,
        created_payments: 1,
        skipped: 3,
        created_personal: 0,
      }),
    ).toBe("Imported 66 expenses and 1 payment; 3 skipped");
  });

  it("sends no markers while the step is off, and drops people without a marker", () => {
    const markers = {
      Sam: { text: "Sam-", at: "start" as const },
      Alex: { text: "  ", at: "end" as const },
    };
    expect(markersPayload(false, markers)).toBeUndefined();
    expect(markersPayload(true, markers)).toEqual({
      Sam: { text: "Sam-", at: "start" },
    });
    expect(markersPayload(true, { Sam: { text: "", at: "start" } })).toBeUndefined();
  });

  const row = (line: number, extra: Partial<PersonalRow> = {}): PersonalRow => ({
    line,
    date: "2026-06-17",
    description: "x",
    stored_description: "x",
    amount_cents: 100,
    currency: "EUR",
    category: "Plane",
    assigned_to: null,
    how: null,
    skipped: false,
    ambiguous: [],
    ...extra,
  });

  it("assigns or skips all rows except those a marker matched, keyed by CSV line", () => {
    const rows = [row(3), row(26, { assigned_to: "Alex", how: "marker" }), row(50, { assigned_to: "Sam", how: "hand" })];
    expect(chooseAll(rows, "Alex", { "50": "Sam" })).toEqual({
      "3": "Alex",
      "50": "Alex",
    });
    expect(chooseAll(rows, "skip", {})).toEqual({ "3": "skip", "50": "skip" });
    const form = csvForm(new File(["x"], "a.csv"), {
      personal: { "3": "skip" },
      markers: { Sam: { text: "S", at: "end" } },
    });
    expect(form.get("personal")).toBe('{"3":"skip"}');
    expect(form.get("markers")).toBe('{"Sam":{"text":"S","at":"end"}}');
    expect(csvForm(new File(["x"], "a.csv"), { personal: {} }).get("personal")).toBeNull();
  });

  it("shows the server's decision for a row and offers only matched people", () => {
    expect(personalValue(row(3))).toBe("");
    expect(personalValue(row(3, { skipped: true }))).toBe("skip");
    expect(personalValue(row(3, { assigned_to: "Sam", how: "marker" }))).toBe("Sam");
    expect(choosablePeople(people, { Alex: 7, Sam: "new", Kim: "ignore" })).toEqual(["Alex", "Sam"]);
  });
});
