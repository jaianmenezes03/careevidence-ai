import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";

import { Timestamp } from "./Timestamp";

it("shows the time in UTC, whatever the offset received", () => {
  render(<Timestamp value="2026-01-15T22:30:00-03:00" />);
  expect(screen.getByText("Jan 16, 2026, 1:30 AM UTC")).toBeInTheDocument();
});

it("shows an unreadable value as received", () => {
  render(<Timestamp value="soon" />);
  expect(screen.getByText("soon")).toBeInTheDocument();
});
