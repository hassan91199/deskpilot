import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import Landing from "./page";

describe("Landing page", () => {
  it("is the Acme Cloud page with a way to log in", () => {
    render(<Landing />);

    expect(screen.getAllByText("Acme Cloud").length).toBeGreaterThan(0);
    expect(screen.getByRole("link", { name: "Log in" })).toHaveAttribute("href", "/login");
    expect(screen.queryByText(/demo/i)).not.toBeInTheDocument();
  });

  it("lists the four plans with the limits the help docs give", () => {
    render(<Landing />);

    for (const plan of ["Free", "Starter", "Pro", "Enterprise"]) {
      expect(screen.getByRole("heading", { name: plan })).toBeInTheDocument();
    }
    expect(screen.getByText("100,000 API calls a month")).toBeInTheDocument();
    expect(screen.getByText("10 seats")).toBeInTheDocument();
  });
});
