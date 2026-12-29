// Ticket 075 on the phone: an account is created through the mail, also from another browser.
import { expect, test } from "./fixtures";
import { apiCall, expectNoHorizontalScroll, shot } from "./helpers";
import { latestMailWith } from "./mail";
import { askForSignUpMail, finishSignUp, flatWithNames, invitedPersonReachesTheGroup, NINA, PASSWORD, signUpScreens } from "./signUp";

test("test_an_invited_person_reaches_the_group_after_the_click", async ({ page, browser }, testInfo) => {
  await invitedPersonReachesTheGroup(page, browser, testInfo);
});

test("test_a_guest_keeps_name_and_balance_when_the_link_is_opened_elsewhere", async ({ page, browser }, testInfo) => {
  const flat = await flatWithNames(page);
  const phone = await (await browser.newContext()).newPage();
  await phone.goto(`/join/${flat.token}`);
  await phone.getByRole("button", { name: "Janet", exact: true }).click();
  await expect(phone).toHaveURL(new RegExp(`/g/${flat.id}/expenses$`));
  await phone.getByRole("region", { name: "Guest" }).getByRole("button", { name: "Create account" }).click();
  await askForSignUpMail(phone.getByRole("dialog", { name: "Create account" }), "Janet", NINA);
  await shot(phone, testInfo, "075", "-guest-sheet");

  const elsewhere = await (await browser.newContext()).newPage();
  await finishSignUp(elsewhere, NINA, PASSWORD);
  await expect(elsewhere).toHaveURL(new RegExp(`/g/${flat.id}/expenses$`));
  const { my_member_id } = (await apiCall(elsewhere, "GET", `/groups/${flat.id}/`)) as { my_member_id: number };
  expect(my_member_id).toBe(flat.ids.Janet);
  await elsewhere.getByRole("link", { name: "Balances" }).click();
  await expect(elsewhere.getByTestId("top-card")).toContainText("you owe 10.00");
  await shot(elsewhere, testInfo, "075", "-balance");

  // The old browser signs in with the password chosen on the other one.
  await phone.goto("/login");
  await phone.getByLabel("Email").fill(NINA);
  await phone.getByLabel("Password").fill(PASSWORD);
  await phone.getByRole("button", { name: "Sign in" }).click();
  await expect(phone.getByRole("link", { name: /Flat/ })).toBeVisible();
});

test("test_a_taken_address_sees_the_same_page_and_gets_the_other_mail", async ({ page }) => {
  await flatWithNames(page);
  await page.context().clearCookies();
  await page.goto("/login");
  await page.getByRole("button", { name: "Create account" }).click();
  await askForSignUpMail(page, "Somebody", "b@example.com");
  const mail = await latestMailWith("b@example.com", "already has a Sharelo account");
  expect(mail).not.toContain("/sign-up/");
});

test("test_sign_up_screens", async ({ page }, testInfo) => {
  await signUpScreens(page, testInfo, expectNoHorizontalScroll);
});
