import { describe, expect, it } from "vitest";

import { highlightParts } from "./highlight";

const marked = (text: string, q: string) =>
  highlightParts(text, q)
    .filter((p) => p.match)
    .map((p) => p.text);

describe("highlightParts (055)", () => {
  it("matches across accents and case and marks the original characters", () => {
    expect(marked("Café", "cafe")).toEqual(["Café"]);
    expect(marked("CAFÉ DE PARIS", "de paris")).toEqual(["DE", "PARIS"]);
    expect(marked("Pizza night", "PIZZA")).toEqual(["Pizza"]);
  });

  it("parts always rebuild the original text", () => {
    const cases: [string, string][] = [
      ["Café crème", "cre"],
      ["ab ab", "ab"],
      ["Straße", "ß"],
      ["😀 pizza 😀", "pizza"],
    ];
    cases.forEach(([text, q]) => {
      expect(
        highlightParts(text, q)
          .map((p) => p.text)
          .join(""),
      ).toBe(text);
    });
  });

  it("marks every occurrence and merges overlapping words", () => {
    expect(marked("ab ab", "ab")).toEqual(["ab", "ab"]);
    expect(marked("Supermarket", "super market")).toEqual(["Supermarket"]);
    expect(marked("abcdef", "abc cd")).toEqual(["abcd"]);
  });

  it("without a match or a query the text is one plain part", () => {
    expect(highlightParts("Rent", "pizza")).toEqual([{ text: "Rent", match: false }]);
    expect(highlightParts("Rent", "")).toEqual([{ text: "Rent", match: false }]);
    expect(highlightParts("Rent", "   ")).toEqual([{ text: "Rent", match: false }]);
    expect(highlightParts("Rent", undefined)).toEqual([{ text: "Rent", match: false }]);
    expect(highlightParts("ab", "abc")).toEqual([{ text: "ab", match: false }]);
    expect(highlightParts("", "a")).toEqual([{ text: "", match: false }]);
  });

  it("letters unaccent maps but NFD keeps (ø, æ, ß) stay plain, never a wrong mark", () => {
    // The server finds these rows (unaccent: ø → o, æ → ae, ß → ss); the client fold does not
    // expand them, so the row shows unmarked text rather than marks on the wrong letters.
    expect(highlightParts("Søren", "soren")).toEqual([{ text: "Søren", match: false }]);
    expect(highlightParts("Ægir bar", "aegir")).toEqual([{ text: "Ægir bar", match: false }]);
    expect(highlightParts("Straße 5", "strasse")).toEqual([{ text: "Straße 5", match: false }]);
    // typed with the same letter they still mark exactly that letter
    expect(marked("Søren", "ø")).toEqual(["ø"]);
    expect(marked("Straße", "STRAß")).toEqual(["Straß"]);
  });
});
