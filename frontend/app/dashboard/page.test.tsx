import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ApiError, getMe, logout } from "@/lib/api";

import Dashboard from "./page";

const router = { push: vi.fn(), replace: vi.fn() };
vi.mock("next/navigation", () => ({ useRouter: () => router }));
vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  getMe: vi.fn(),
  logout: vi.fn(),
  streamChat: vi.fn(),
}));

const ME = {
  email: "ops@aeonrobotics.example",
  role: "customer",
  account: {
    id: "acct-1",
    name: "Aeon Robotics",
    email: "ops@aeonrobotics.example",
    plan: "pro",
    seats_used: 8,
    seat_limit: 10,
    billing_cycle: "monthly",
    renewal_date: "2027-01-15",
    status: "active",
  },
};

afterEach(() => {
  vi.mocked(getMe).mockReset();
  vi.mocked(logout).mockReset();
  router.push.mockReset();
  router.replace.mockReset();
});

describe("Dashboard", () => {
  it("shows the signed-in customer's account, taken from the login", async () => {
    vi.mocked(getMe).mockResolvedValue(ME);
    render(<Dashboard />);

    expect(await screen.findByRole("heading", { name: "Aeon Robotics" })).toBeInTheDocument();
    expect(screen.getByText("Pro")).toBeInTheDocument();
    expect(screen.getByText("8 of 10")).toBeInTheDocument();
    expect(screen.getByText("2027-01-15")).toBeInTheDocument();
    expect(screen.getByText("ops@aeonrobotics.example", { selector: "span" })).toBeInTheDocument();
    expect(screen.queryByRole("combobox")).not.toBeInTheDocument();
  });

  it("has the support chat button in the corner", async () => {
    vi.mocked(getMe).mockResolvedValue(ME);
    render(<Dashboard />);

    expect(
      await screen.findByRole("button", { name: /have a question\? reach out to us/i }),
    ).toBeInTheDocument();
    expect(screen.queryByText(/demo/i)).not.toBeInTheDocument();
  });

  it("sends a visitor who is not signed in to the login page", async () => {
    vi.mocked(getMe).mockRejectedValue(new ApiError(401, "no"));
    render(<Dashboard />);

    await waitFor(() => expect(router.replace).toHaveBeenCalledWith("/login"));
  });

  it("says so when the account cannot be loaded for another reason", async () => {
    vi.mocked(getMe).mockRejectedValue(new Error("network"));
    render(<Dashboard />);

    expect(await screen.findByText(/couldn't load your account/i)).toBeInTheDocument();
    expect(router.replace).not.toHaveBeenCalled();
  });

  it("signs out and goes back to the landing page", async () => {
    const user = userEvent.setup();
    vi.mocked(getMe).mockResolvedValue(ME);
    vi.mocked(logout).mockResolvedValue(undefined);
    render(<Dashboard />);

    await user.click(await screen.findByRole("button", { name: "Sign out" }));

    expect(logout).toHaveBeenCalledWith();
    expect(router.replace).toHaveBeenCalledWith("/");
  });

  it("still leaves when the sign-out call fails", async () => {
    const user = userEvent.setup();
    vi.mocked(getMe).mockResolvedValue(ME);
    vi.mocked(logout).mockRejectedValue(new Error("network"));
    render(<Dashboard />);

    await user.click(await screen.findByRole("button", { name: "Sign out" }));

    await waitFor(() => expect(router.replace).toHaveBeenCalledWith("/"));
  });
});
