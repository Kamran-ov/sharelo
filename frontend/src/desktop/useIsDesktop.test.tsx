import { act, fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";

import ReviewPrint from "../components/ReviewPrint";
import { resetWidth, setWidth } from "./testing";
import { layoutHolds, useHoldLayout, useIsDesktop } from "./useIsDesktop";

function Probe() {
  return <p data-testid="layout">{useIsDesktop() ? "desktop" : "phone"}</p>;
}

function Holder({ active }: { active?: boolean }) {
  useHoldLayout(active);
  return null;
}

const layout = () => screen.getByTestId("layout").textContent;
const settle = () => act(async () => {});

afterEach(() => resetWidth());

test("test_desktop_from_1024_px_phone_below", () => {
  setWidth(1023);
  const { unmount } = render(<Probe />);
  expect(screen.getByTestId("layout")).toHaveTextContent("phone");
  unmount();
  setWidth(1024);
  render(<Probe />);
  expect(screen.getByTestId("layout")).toHaveTextContent("desktop");
});

test("test_layout_follows_a_resize", () => {
  setWidth(1440);
  render(<Probe />);
  expect(screen.getByTestId("layout")).toHaveTextContent("desktop");
  setWidth(390);
  expect(screen.getByTestId("layout")).toHaveTextContent("phone");
  setWidth(1280);
  expect(screen.getByTestId("layout")).toHaveTextContent("desktop");
});

test("test_paper_width_does_not_swap_the_layout_under_a_print_view", async () => {
  vi.stubGlobal("print", () => {});
  setWidth(1440);
  const app = (printing: boolean) => (
    <>
      <Probe />
      {printing && <ReviewPrint model={{ title: "2025", until: null, headline: "", compare: "", sections: [] }} onDone={() => {}} />}
    </>
  );
  const { rerender } = render(app(true));
  setWidth(794); // A4
  expect(screen.getByTestId("layout")).toHaveTextContent("desktop");
  rerender(app(false));
  await settle();
  setWidth(390);
  expect(screen.getByTestId("layout")).toHaveTextContent("phone");
  vi.unstubAllGlobals();
});

test("test_no_match_media_means_phone", () => {
  expect(typeof window.matchMedia).not.toBe("function");
  render(<Probe />);
  expect(screen.getByTestId("layout")).toHaveTextContent("phone");
});

test.each([
  ["desktop", 1440, 960, "phone"],
  ["phone", 390, 1440, "desktop"],
])("test_an_open_%s_part_keeps_the_layout_until_the_last_one_closes", async (before, from, to, after) => {
  setWidth(from);
  const app = (n: number) => (
    <>
      <Probe />
      {n > 0 && <Holder />}
      {n > 1 && <Holder />}
    </>
  );
  const { rerender } = render(app(2));
  setWidth(to);
  expect(layout()).toBe(before);
  rerender(app(1));
  await settle();
  expect(layout()).toBe(before);
  rerender(app(0));
  await settle();
  expect(layoutHolds()).toBe(0);
  expect(layout()).toBe(after);
});

test("test_a_narrow_moment_leaves_no_trace", async () => {
  setWidth(1440);
  render(
    <>
      <Probe />
      <Holder />
    </>,
  );
  const seen: (string | null)[] = [];
  const watch = new MutationObserver(() => seen.push(layout()));
  watch.observe(screen.getByTestId("layout"), { characterData: true, childList: true, subtree: true });
  setWidth(1);
  setWidth(1440);
  await settle();
  watch.disconnect();
  expect(seen).toEqual([]);
});

test("test_a_panel_replaced_by_another_does_not_swap_the_layout", async () => {
  const mounts = vi.fn();
  function Page() {
    const [which, setWhich] = useState("pay");
    useState(mounts);
    return (
      <>
        <button onClick={() => setWhich("remind")}>Next</button>
        <Holder key={which} />
      </>
    );
  }
  // As `App.tsx`: another layout mounts the page again.
  function App() {
    return useIsDesktop() ? <Page key="desktop" /> : <Page key="phone" />;
  }
  setWidth(1440);
  render(<App />);
  setWidth(960);
  fireEvent.click(screen.getByText("Next"));
  await settle();
  expect(mounts).toHaveBeenCalledTimes(1);
  expect(layoutHolds()).toBe(1);
});

test("test_an_inactive_hold_does_not_hold", async () => {
  setWidth(1440);
  const app = (active: boolean) => (
    <>
      <Probe />
      <Holder active={active} />
    </>
  );
  const { rerender } = render(app(true));
  setWidth(960);
  expect(layout()).toBe("desktop");
  // Still mounted, but closed.
  rerender(app(false));
  await settle();
  expect(layoutHolds()).toBe(0);
  expect(layout()).toBe("phone");
});
