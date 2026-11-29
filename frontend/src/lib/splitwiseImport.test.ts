import { describe, expect, it } from "vitest";

import { canGoToPreview, choiceFromSelect, csvForm, importLine, initialMatches, peoplePayload, type Person } from "./splitwiseImport";

const people: Person[] = [
  { name: "Alex", has_amounts: true, suggested_member_id: 7 },
  { name: "Sam", has_amounts: true, suggested_member_id: null },
  { name: "Kim", has_amounts: false, suggested_member_id: null },
];

describe("splitwise CSV import helpers", () => {
  it("pre-selects exact name matches only, and leaves all-zero people out", () => {
    expect(initialMatches(people)).toEqual({ Alex: 7, Kim: "ignore" });
  });

  it("cannot go to the preview while a person with amounts is unmatched or left out", () => {
    expect(canGoToPreview(people, { Alex: 7, Kim: "ignore" })).toBe(false);
    expect(canGoToPreview(people, { Alex: 7, Sam: "ignore", Kim: "ignore" })).toBe(false);
    expect(canGoToPreview(people, { Alex: 7, Sam: "new", Kim: "ignore" })).toBe(true);
  });

  it("maps the choices to the API shape", () => {
    expect(peoplePayload(people, { Alex: 7, Sam: "new" })).toEqual({ Alex: 7, Sam: "new", Kim: "ignore" });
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
});
