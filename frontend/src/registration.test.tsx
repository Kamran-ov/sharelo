import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";

import AuthForm, { REGISTRATION_CLOSED_TEXT } from "./components/AuthForm";
import { ROUTER_FUTURE } from "./lib/router";

afterEach(() => vi.unstubAllGlobals());

function renderForm(props: { canRegister: boolean; startCreating?: boolean }) {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      {/* 028: the form links to /forgot, so it needs a router */}
      <MemoryRouter future={ROUTER_FUTURE}>
        <AuthForm googleEnabled={false} onSignedIn={() => {}} {...props} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

test("create_account_hidden_when_registration_closed", () => {
  renderForm({ canRegister: false });
  expect(screen.getByRole("heading", { name: "Sign in" })).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Create account" })).not.toBeInTheDocument();
});

test("closed_registration_forces_sign_in_even_when_starting_to_create", () => {
  renderForm({ canRegister: false, startCreating: true });
  expect(screen.getByRole("heading", { name: "Sign in" })).toBeInTheDocument();
  expect(screen.queryByLabelText("Your name")).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Create account" })).not.toBeInTheDocument();
});

test("create_account_offered_when_registration_allowed", () => {
  renderForm({ canRegister: true });
  fireEvent.click(screen.getByRole("button", { name: "Create account" }));
  expect(screen.getByRole("heading", { name: "Create account" })).toBeInTheDocument();
  expect(screen.getByLabelText("Your name")).toBeInTheDocument();
});

test("registration_closed_error_reads_as_sign_up_closed", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () =>
      new Response(JSON.stringify({ code: "registration_closed", detail: "registration_closed: x" }), { status: 403 }),
    ),
  );
  renderForm({ canRegister: true, startCreating: true });
  fireEvent.change(screen.getByLabelText("Your name"), { target: { value: "Ann" } });
  fireEvent.change(screen.getByLabelText("Email"), { target: { value: "ann@example.com" } });
  fireEvent.change(screen.getByLabelText("Password"), { target: { value: "a-long-password-1" } });
  fireEvent.click(screen.getAllByRole("button", { name: "Create account" })[0]);
  expect(await screen.findByRole("alert")).toHaveTextContent(REGISTRATION_CLOSED_TEXT);
});
