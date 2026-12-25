// Ticket 065: the e2e KEY reads the image's text by recording `fillText`. Text put on the canvas in
// any other way would escape it, so the drawing code may not use one.
import { readFileSync } from "node:fs";
import path from "node:path";

const OTHER_WAYS = /strokeText|drawImage|putImageData|foreignObject|<svg/i;

test("test_review_image_draws_text_only_with_fillText", () => {
  const text = readFileSync(path.resolve(__dirname, "../src/lib/reviewImage.ts"), "utf8");
  expect(text).toContain("fillText(");
  expect(text).not.toMatch(OTHER_WAYS);
});

test("the scan catches another way of drawing text", () => {
  expect("ctx.strokeText(a, 1, 2)").toMatch(OTHER_WAYS);
  expect("ctx.drawImage(svg, 0, 0)").toMatch(OTHER_WAYS);
});
