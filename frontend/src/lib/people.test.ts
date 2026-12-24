import { differenceText, EVERYONE, lensListLink, lensParams, mapPerson, peopleOf, personFill, readKind, readLens, type Person } from "./people";

const members = [
  { id: 1, display_name: "Annie", profile_id: 71, color_slot: 1 },
  { id: 2, display_name: "Bea", profile_id: 72, color_slot: 2 },
  { id: 3, display_name: "Gus", profile_id: null, color_slot: 3 },
] as unknown as Parameters<typeof mapPerson>[2]["members"];
const group = { members };
const HOME: Person[] = [
  { id: 71, label: "Ann", slot: 1 },
  { id: 72, label: "Bea", slot: 2 },
];
const range = { from: "2026-11-01", to: "2026-11-30" };

test("test_people_are_members_in_a_group_and_profiles_in_home", () => {
  expect(peopleOf(group, "group").map((p) => p.id)).toEqual([1, 2, 3]);
  expect(peopleOf(group, "home").map((p) => p.id)).toEqual([71, 72]); // the guest is nobody in Home
});

test("test_lens_round_trips_through_the_url", () => {
  const { lens, unknown } = readLens(new URLSearchParams("person=72&measure=paid"), HOME);
  expect(unknown).toBe(false);
  expect(new URLSearchParams(lensParams(lens)).toString()).toBe("person=72&measure=paid");
  expect(lensParams(readLens(new URLSearchParams(""), HOME).lens)).toEqual({});
});

test("test_unknown_person_shows_everyone_and_is_reported", () => {
  for (const raw of ["999", "x", ""]) expect(readLens(new URLSearchParams({ person: raw }), HOME)).toEqual({ lens: EVERYONE, unknown: true });
  // a personal tracker ignores the keys altogether
  expect(readLens(new URLSearchParams("person=999&measure=paid"), HOME.slice(0, 1))).toEqual({ lens: EVERYONE, unknown: false });
});

test("test_scope_switch_maps_the_person_by_profile_or_drops_them", () => {
  expect(mapPerson(1, "home", group, HOME)).toBe(71);
  expect(mapPerson(71, "group", group, HOME)).toBe(1);
  expect(mapPerson(3, "home", group, HOME)).toBeNull(); // a guest is not in Home
  expect(mapPerson(99, "group", group, HOME)).toBeNull();
  expect(mapPerson(null, "home", group, HOME)).toBeNull();
});

test("test_difference_wording_is_neutral_and_follows_the_sign_of_a_minus_b", () => {
  expect(differenceText("Kami", "Cami", 12000)).toBe("Kami 120.00 more than Cami");
  expect(differenceText("Kami", "Cami", -12000)).toBe("Cami 120.00 more than Kami");
  expect(differenceText("Kami", "Cami", 0)).toBe("The same for both");
});

test("test_color_follows_the_slot_not_the_position", () => {
  const byAmount = [...HOME].reverse();
  expect(byAmount.map((p) => personFill(p.slot))).toEqual(["bg-person-2", "bg-person-1"]);
  expect(personFill(9)).toBe(personFill(1));
});

test("test_kind_reads_only_known_values", () => {
  expect(readKind(new URLSearchParams("kind=shared"))).toBe("shared");
  expect(readKind(new URLSearchParams("kind=both"))).toBe("all");
});

describe("the list behind a number", () => {
  const ann = { person: HOME[0], measure: "spent" as const };
  const at = { groupId: 5, mainGroupId: 7, range };

  test("test_group_numbers_open_the_groups_own_list", () => {
    const lens = { person: { id: 2, label: "Bea", slot: 2 }, measure: "spent" as const };
    expect(lensListLink(lens, { ...at, scope: "group", category: "20", kind: "personal" })).toBe("/g/5/expenses?from=2026-11-01&to=2026-11-30&category=20&share_of=2&kind=personal");
    expect(lensListLink({ ...lens, measure: "paid" }, { ...at, scope: "group" })).toBe("/g/5/expenses?from=2026-11-01&to=2026-11-30&payer=2");
  });

  test("test_home_numbers_open_the_home_list_with_profiles", () => {
    expect(lensListLink(ann, { ...at, scope: "home" })).toBe("/g/7/expenses?from=2026-11-01&to=2026-11-30&share_of=71&home=1");
    expect(lensListLink(ann, { ...at, scope: "home", group: 5 })).toBe("/g/7/expenses?from=2026-11-01&to=2026-11-30&share_of=71&group=5&home=1");
    expect(lensListLink({ person: null, measure: "paid" }, { ...at, scope: "home" })).toBe("/g/7/expenses?from=2026-11-01&to=2026-11-30&our_paid=1&home=1");
  });
});
