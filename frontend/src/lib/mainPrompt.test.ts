import { dismissPrompt, mainGroupSentence, promptDismissed, shouldPromptMain } from "./mainPrompt";

const group = { id: 3, my_member_id: 11, members: [{ id: 11, profile_id: 7 }, { id: 12, profile_id: null }] };
const me = (main: number | null) => ({ authenticated: true, profile: { id: 7, main_group_id: main } });

afterEach(() => window.localStorage.clear());

test("test_prompt_shows_for_a_profile_member_without_a_main_group", () => {
  expect(shouldPromptMain(me(null), group)).toBe(true);
  expect(shouldPromptMain(me(3), group)).toBe(false);
  expect(shouldPromptMain({ authenticated: false, profile: null }, group)).toBe(false);
  expect(shouldPromptMain(me(null), { ...group, my_member_id: 12 })).toBe(false);
});

test("test_not_now_is_remembered_per_profile_and_group", () => {
  dismissPrompt(7, 3);
  expect(promptDismissed(7, 3)).toBe(true);
  expect(promptDismissed(7, 4)).toBe(false);
  expect(promptDismissed(8, 3)).toBe(false);
  expect(shouldPromptMain(me(null), group)).toBe(false);
});

test("test_storage_that_throws_shows_the_prompt_and_does_not_crash", () => {
  const get = vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
    throw new Error("private mode");
  });
  const set = vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
    throw new Error("private mode");
  });
  expect(() => dismissPrompt(7, 3)).not.toThrow();
  expect(shouldPromptMain(me(null), group)).toBe(true);
  get.mockRestore();
  set.mockRestore();
});

test("test_main_group_sentence_names_both_groups_or_the_first_home", () => {
  expect(mainGroupSentence("Trip", "Home")).toBe("Your linked groups will feed Trip instead of Home; other people's Home doesn't change.");
  expect(mainGroupSentence("Home", null)).toBe("Home becomes your Home and your other groups are linked to it.");
});
