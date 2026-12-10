import { readFileSync } from "node:fs";
import path from "node:path";

import { appPaths, DESKTOP_ROUTES } from "./routeList";

// 055 KEY companion: the e2e sweep opens DESKTOP_ROUTES; this keeps that list equal to App.tsx.
const APP = readFileSync(path.resolve(__dirname, "../App.tsx"), "utf8");

describe("desktop route list (055)", () => {
  it("every App route is in the desktop route list, and nothing stale", () => {
    const inApp = appPaths(APP).sort();
    const listed = DESKTOP_ROUTES.map((r) => r.path).sort();
    expect(listed).toEqual(inApp);
  });

  it("the parser sees every kind of route it must", () => {
    const sample = `<Route path="/a" element={<A />} />\n<Route index element={<B />} />\n<Route\n  path="c/:id"\n  element={x}\n/>\n<Route element={<Frame />}>`;
    expect(appPaths(sample).sort()).toEqual(["", "/a", "c/:id"]);
  });

  it("a screen names its marker and a redirect names where it lands", () => {
    DESKTOP_ROUTES.forEach((r) => {
      if (r.kind === "screen") expect(r.screen, r.path).toBeTruthy();
      else expect(r.lands, r.path).toBeTruthy();
      expect(r.url.startsWith("/"), r.path).toBe(true);
    });
  });
});
