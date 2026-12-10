// Ticket 058: the icons and colours a household may give a category come from the server's lists
// (OpenAPI enums of SubCategory.icon/color); each must be drawable here: an icon path in
// components/Icon.tsx and a `--category-N` token in tokens.css, mapped in theme.css.
import { readFileSync } from "node:fs";
import path from "node:path";

import schema from "../src/api/schema.json";
import { CATEGORY_COLORS, CATEGORY_ICONS } from "../src/lib/categories";

const SRC = path.resolve(__dirname, "..", "src");

type Node = { enum?: string[]; $ref?: string; oneOf?: Node[]; properties?: Record<string, Node> };
const schemas = (schema as unknown as { components: { schemas: Record<string, Node> } }).components.schemas;

const resolve = (n: Node): Node => (n.$ref ? resolve(schemas[n.$ref.split("/").pop() as string]) : n);

/** The non-blank values of SubCategory.icon / .color (drf-spectacular: oneOf [XEnum, BlankEnum]). */
function enumOf(field: "icon" | "color"): string[] {
  const prop = resolve(schemas.SubCategory.properties![field]);
  const parts = prop.oneOf ? prop.oneOf.map(resolve) : [prop];
  return parts.flatMap((p) => p.enum ?? []).filter((v) => v !== "");
}

test("every server icon is drawn and offered", () => {
  const icons = readFileSync(path.join(SRC, "components/Icon.tsx"), "utf8");
  for (const name of enumOf("icon")) expect(icons).toMatch(new RegExp(`\\n  ${name}: "`));
  expect([...CATEGORY_ICONS]).toEqual(enumOf("icon"));
});

test("every server colour has a light and dark token and a theme class", () => {
  const tokens = readFileSync(path.join(SRC, "styles/tokens.css"), "utf8");
  const theme = readFileSync(path.join(SRC, "styles/theme.css"), "utf8");
  for (const c of enumOf("color")) {
    const n = c.replace("cat-", "");
    expect(tokens.match(new RegExp(`--category-${n}:`, "g"))?.length).toBe(2);
    expect(theme).toContain(`--color-category-${n}: var(--category-${n});`);
  }
  expect([...CATEGORY_COLORS]).toEqual(enumOf("color"));
});
