import { goTarget } from "./DesktopShell";
import { G_TIMEOUT_MS, isTyping, shortcutFor, type KeyLike } from "./shortcuts";

const at = (key: string, extra: Partial<KeyLike> = {}): KeyLike => ({ key, target: document.body, ...extra });

test("test_n_slash_question_and_g_sequences_map_to_actions", () => {
  expect(shortcutFor(at("n"), null, 0).action).toBe("add");
  expect(shortcutFor(at("N"), null, 0).action).toBe("add");
  expect(shortcutFor(at("/"), null, 0).action).toBe("search");
  expect(shortcutFor(at("?"), null, 0).action).toBe("help");
  const g = shortcutFor(at("g"), null, 1000);
  expect(g).toEqual({ action: null, gAt: 1000 });
  expect(shortcutFor(at("e"), 1000, 1200).action).toBe("go-expenses");
  expect(shortcutFor(at("B"), 1000, 1200).action).toBe("go-balances");
  expect(shortcutFor(at("i"), 1000, 1200).action).toBe("go-insights");
  expect(shortcutFor(at("r"), 1000, 1200).action).toBe("go-recurring");
  expect(shortcutFor(at("e"), null, 1200).action).toBeNull();
});

test("test_shortcuts_ignored_while_typing_in_a_field", () => {
  const fields = [document.createElement("input"), document.createElement("textarea"), document.createElement("select")];
  const editable = document.createElement("div");
  editable.setAttribute("contenteditable", "true");
  const inside = document.createElement("span");
  editable.appendChild(inside);
  for (const el of [...fields, editable, inside]) {
    document.body.appendChild(el.parentElement === editable ? editable : el);
    expect(isTyping(el)).toBe(true);
    expect(shortcutFor(at("n", { target: el }), null, 0).action).toBeNull();
    expect(shortcutFor(at("e", { target: el }), 0, 10).action).toBeNull();
  }
});

test("test_same_key_outside_a_field_fires", () => {
  const button = document.createElement("button");
  document.body.appendChild(button);
  expect(isTyping(button)).toBe(false);
  expect(shortcutFor(at("n", { target: button }), null, 0).action).toBe("add");
});

test("test_modifier_keys_pass_through_to_browser", () => {
  expect(shortcutFor(at("n", { ctrlKey: true }), null, 0).action).toBeNull();
  expect(shortcutFor(at("n", { metaKey: true }), null, 0).action).toBeNull();
  expect(shortcutFor(at("/", { altKey: true }), null, 0).action).toBeNull();
});

test("test_g_sequence_expires_after_1500_ms", () => {
  expect(shortcutFor(at("b"), 0, G_TIMEOUT_MS).action).toBe("go-balances");
  expect(shortcutFor(at("b"), 0, G_TIMEOUT_MS + 1).action).toBeNull();
});

const groups = [
  { id: 1, name: "Home", currency: "EUR", is_main: true, link_active: null, is_solo: false, kind: "home" as const, pantry_on: false },
  { id: 2, name: "Diary", currency: "EUR", is_main: false, link_active: true, is_solo: true, kind: "other" as const, pantry_on: false },
];

test("test_g_b_in_a_solo_group_does_nothing", () => {
  expect(goTarget("go-balances", 2, 1, groups)).toBeNull();
  expect(goTarget("go-expenses", 2, 1, groups)).toBe("/g/2/expenses");
  expect(goTarget("go-balances", 1, 1, groups)).toBe("/g/1/balances");
});

test("test_g_keys_outside_a_group_use_the_main_group_or_do_nothing", () => {
  expect(goTarget("go-insights", null, 1, groups)).toBe("/g/1/insights");
  expect(goTarget("go-insights", null, null, groups)).toBeNull();
});
