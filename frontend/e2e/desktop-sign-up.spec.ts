// Ticket 075 on the desktop: the same way, inside the frame of the public pages.
import { test } from "./fixtures";
import { invitedPersonReachesTheGroup, signUpScreens } from "./signUp";

test("test_desktop_an_invited_person_reaches_the_group_after_the_click", async ({ page, browser }, testInfo) => {
  await invitedPersonReachesTheGroup(page, browser, testInfo);
});

test("test_desktop_sign_up_screens", async ({ page }, testInfo) => {
  await signUpScreens(page, testInfo);
});
