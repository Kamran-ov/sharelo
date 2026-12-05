import { expect, test as base } from "@playwright/test";

import { backendPort, previewPort } from "../playwright.config";

export type E2EOptions = {
  /** Which of the worker's servers baseURL points at: its vite preview, or its Django (`served`). */
  target: "preview" | "backend";
};

/** Every spec imports `test` from here: baseURL is the CURRENT worker's server (ticket 034).
 * parallelIndex is stable per worker slot (0..workers-1), so it matches the webServer list. */
export const test = base.extend<E2EOptions>({
  target: ["preview", { option: true }],
  baseURL: async ({ target }, use, testInfo) => {
    const port = target === "backend" ? backendPort(testInfo.parallelIndex) : previewPort(testInfo.parallelIndex);
    await use(`http://localhost:${port}`);
  },
});

export { expect };
