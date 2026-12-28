import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";

import { App } from "./App";

it("labels the workspace as synthetic", () => {
  render(<App fixture={false} />);
  expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("CareEvidence AI");
  expect(screen.getByText(/synthetic workspace/i)).toBeInTheDocument();
  expect(screen.queryByRole("note")).not.toBeInTheDocument();
});

it("says so when the data comes from fixtures", () => {
  render(<App fixture />);
  expect(screen.getByRole("note")).toHaveTextContent(/fixture data/i);
});
