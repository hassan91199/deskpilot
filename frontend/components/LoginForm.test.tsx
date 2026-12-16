import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ApiError, login } from "@/lib/api";

import { LoginForm } from "./LoginForm";

vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  login: vi.fn(),
}));

const mockedLogin = vi.mocked(login);

async function fillAndSubmit(user: ReturnType<typeof userEvent.setup>) {
  await user.type(screen.getByLabelText("Email"), "ops@aeon.example");
  await user.type(screen.getByLabelText("Password"), "a long password");
  await user.click(screen.getByRole("button", { name: /sign in/i }));
}

afterEach(() => {
  mockedLogin.mockReset();
});

describe("LoginForm", () => {
  it("signs a customer in and then calls onSuccess", async () => {
    const user = userEvent.setup();
    const onSuccess = vi.fn();
    mockedLogin.mockResolvedValue(undefined);
    render(<LoginForm onSuccess={onSuccess} />);

    await fillAndSubmit(user);

    expect(mockedLogin).toHaveBeenCalledWith("ops@aeon.example", "a long password", false);
    expect(onSuccess).toHaveBeenCalled();
  });

  it("uses the admin login on the admin form", async () => {
    const user = userEvent.setup();
    mockedLogin.mockResolvedValue(undefined);
    render(<LoginForm admin onSuccess={() => {}} />);

    await fillAndSubmit(user);

    expect(mockedLogin).toHaveBeenCalledWith("ops@aeon.example", "a long password", true);
    expect(screen.getByRole("button", { name: /admin panel/i })).toBeInTheDocument();
  });

  it("says the same thing for any wrong email or password", async () => {
    const user = userEvent.setup();
    const onSuccess = vi.fn();
    mockedLogin.mockRejectedValue(new ApiError(401, "no"));
    render(<LoginForm onSuccess={onSuccess} />);

    await fillAndSubmit(user);

    expect(await screen.findByRole("alert")).toHaveTextContent("Incorrect email or password.");
    expect(onSuccess).not.toHaveBeenCalled();
  });

  it("tells the visitor to wait after too many attempts", async () => {
    const user = userEvent.setup();
    mockedLogin.mockRejectedValue(new ApiError(429, "no"));
    render(<LoginForm onSuccess={() => {}} />);

    await fillAndSubmit(user);

    expect(await screen.findByRole("alert")).toHaveTextContent(/too many attempts/i);
  });

  it("shows a plain message for any other failure", async () => {
    const user = userEvent.setup();
    mockedLogin.mockRejectedValue(new Error("network"));
    render(<LoginForm onSuccess={() => {}} />);

    await fillAndSubmit(user);

    expect(await screen.findByRole("alert")).toHaveTextContent(/couldn't sign you in/i);
  });
});
