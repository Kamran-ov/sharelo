import { describe, expect, it } from "vitest";

import { versionText } from "./version";

describe("versionText", () => {
  it("shows the deployed commit and its UTC date", () => {
    expect(versionText({ commit: "abc1234", deployed_at: "2026-11-28T03:30:00Z" })).toBe(
      "Version abc1234, deployed 28 Nov 2026",
    );
  });

  it("dates a late-evening deploy by its UTC day, not the viewer's (Rome would say 29 Nov)", () => {
    expect(versionText({ commit: "abc1234", deployed_at: "2026-11-28T23:30:00Z" })).toBe(
      "Version abc1234, deployed 28 Nov 2026",
    );
  });

  it("says development build when nothing was deployed", () => {
    expect(versionText({ commit: null, deployed_at: null })).toBe("Version: development build");
    expect(versionText(undefined)).toBe("Version: development build");
  });
});
