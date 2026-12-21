import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { login } from "@/lib/api";

import AdminLogin from "../admin/login/page";
import CustomerLogin from "./page";

const router = { push: vi.fn(), replace: vi.fn() };
vi.mock("next/navigation", () => ({ useRouter: () => router }));
vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  login: vi.fn().mockResolvedValue(undefined),
}));

async function signIn(user: ReturnType<typeof userEvent.setup>, button: RegExp) {
  await user.type(screen.getByLabelText("Email"), "a@b.example");
  await user.type(screen.getByLabelText("Password"), "a long password");
  await user.click(screen.getByRole("button", { name: button }));
}

describe("login pages", () => {
  it("a customer lands on the dashboard", async () => {
    const user = userEvent.setup();
    render(<CustomerLogin />);

    await signIn(user, /^sign in$/i);

    expect(login).toHaveBeenLastCalledWith("a@b.example", "a long password", false);
    expect(router.push).toHaveBeenCalledWith("/dashboard");
  });

  it("an admin lands on the admin panel, through the admin login", async () => {
    const user = userEvent.setup();
    render(<AdminLogin />);

    await signIn(user, /admin panel/i);

    expect(login).toHaveBeenLastCalledWith("a@b.example", "a long password", true);
    expect(router.push).toHaveBeenCalledWith("/admin");
  });
});
