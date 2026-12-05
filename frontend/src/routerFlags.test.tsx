// Ticket 026. React Router warns once per flag per module instance (vitest isolates each file),
// so the order of these two tests is part of the test: flags first, then the provoking render.
import { render } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";

import { ROUTER_FUTURE } from "./lib/router";
import { takeRouterFlagWarnings } from "./setupTests";

test("router with future flags prints no warning", () => {
  render(<MemoryRouter future={ROUTER_FUTURE}><p>page</p></MemoryRouter>);
  expect(takeRouterFlagWarnings()).toEqual([]);
});

test("router without future flags is caught", () => {
  render(<MemoryRouter><p>page</p></MemoryRouter>);
  const caught = takeRouterFlagWarnings();
  expect(caught.some((w) => w.includes("v7_startTransition"))).toBe(true);
  expect(caught.some((w) => w.includes("v7_relativeSplatPath"))).toBe(true);
});
