import { render, screen } from "@testing-library/react";

import { resetWidth, setWidth } from "./testing";
import { useIsDesktop } from "./useIsDesktop";

function Probe() {
  return <p data-testid="layout">{useIsDesktop() ? "desktop" : "phone"}</p>;
}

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

test("test_no_match_media_means_phone", () => {
  expect(typeof window.matchMedia).not.toBe("function");
  render(<Probe />);
  expect(screen.getByTestId("layout")).toHaveTextContent("phone");
});
