import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { SeverityBadge } from "./SeverityBadge";

describe("SeverityBadge", () => {
  it("renders the known label and severity-specific class for each severity", () => {
    render(<SeverityBadge severity="critical" />);
    const badge = screen.getByText("Critical");
    expect(badge).toHaveClass("badge", "badge-severity-critical");
  });

  it("falls back to the raw value for an unrecognized severity", () => {
    render(<SeverityBadge severity="mystery" />);
    expect(screen.getByText("mystery")).toHaveClass("badge-severity-mystery");
  });
});