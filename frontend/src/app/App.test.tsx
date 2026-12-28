import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";

import { App } from "./App";

it("labels the workspace as synthetic", () => {
  render(<App />);
  expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("CareEvidence AI");
  expect(screen.getByText(/synthetic workspace/i)).toBeInTheDocument();
});
