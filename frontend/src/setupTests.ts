import "@testing-library/jest-dom/vitest";
import { configure } from "@testing-library/react";
import { vi } from "vitest";

// 077: in `make test` pytest keeps every core busy, and Testing Library's one second was sometimes too short. A longer
// wait costs time only when a test fails. The limit of a whole test stays above it, or a failure would say "Test timed
// out" and not which element is missing.
const ELEMENT_WAIT_MS = 5000;
configure({ asyncUtilTimeout: ELEMENT_WAIT_MS });
vi.setConfig({ testTimeout: 4 * ELEMENT_WAIT_MS });

// 074: since version 31 jsdom has matchMedia and a window 1024 px wide, which is our desktop. A test that sets no width
// means the phone (052, desktop/testing.ts sets one).
Reflect.deleteProperty(window, "matchMedia");
