import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { StatusBadge } from "./StatusBadge";

describe("StatusBadge", () => {
  it("renders a human label for a review status", () => {
    render(<StatusBadge status="partial_budget_exceeded" />);
    expect(screen.getByText("Partial (Budget Exceeded)")).toHaveClass(
      "badge-status-partial_budget_exceeded",
    );
  });

  it("renders a human label for a finding status", () => {
    render(<StatusBadge status="muted" />);
    expect(screen.getByText("Muted")).toHaveClass("badge-status-muted");
  });

  it("falls back to the raw value for an unrecognized status", () => {
    render(<StatusBadge status="mystery" />);
    expect(screen.getByText("mystery")).toHaveClass("badge-status-mystery");
  });
});