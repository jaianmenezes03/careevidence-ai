import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";

import { inlineLink } from "./inlineLink";
import { LongId } from "./LongId";

it.each([
  ["case_gate_policy_gap", "case_|gate_|policy_|gap"],
  ["temporal.context_validity", "temporal.|context_|validity"],
  ["doc_syn_form/v2", "doc_|syn_|form/|v2"],
  ["a__b_", "a__|b_"],
  ["referral-form", "referral-form"],
])("%s can break after its separators only", (id, expected) => {
  const { container } = render(<LongId>{id}</LongId>);
  expect(container.querySelector("span")?.innerHTML.replaceAll("<wbr>", "|")).toBe(expected);
  expect(container).toHaveTextContent(id);
});

it("keeps the exact ID as the name of a link", () => {
  render(
    <a href="/cases" className={inlineLink}>
      <LongId>case_syn_01</LongId>
    </a>,
  );
  expect(screen.getByRole("link", { name: "case_syn_01" })).toBeInTheDocument();
});
