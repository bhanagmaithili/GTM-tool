import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { CaseStudyInputs } from "./CaseStudyInputs";
import { isCaseStudy } from "./planFilters";

describe("CaseStudyInputs", () => {
  it("is for a case study channel only", () => {
    expect(isCaseStudy("Case studies")).toBe(true);
    expect(isCaseStudy("Blog articles")).toBe(false);
    expect(isCaseStudy(null)).toBe(false);
  });
  it("has a box each for the customer context, the implementation notes and the checked results, and reports each change", async () => {
    const onChange = vi.fn();
    render(<CaseStudyInputs value={{ customer_context: "A SaaS vendor", implementation_notes: null, verified_metrics: ["Go-live in 9 weeks"] }} onChange={onChange} />);
    expect((screen.getByLabelText("Customer context") as HTMLTextAreaElement).value).toBe("A SaaS vendor");
    expect((screen.getByLabelText("Results the team has checked") as HTMLTextAreaElement).value).toBe("Go-live in 9 weeks");
    await userEvent.type(screen.getByLabelText("Implementation notes"), "x");
    expect(onChange).toHaveBeenLastCalledWith({ customer_context: "A SaaS vendor", implementation_notes: "x", verified_metrics: ["Go-live in 9 weeks"] });
  });
  it("starts empty for a slot with no inputs yet", () => {
    render(<CaseStudyInputs value={undefined} onChange={() => {}} />);
    expect((screen.getByLabelText("Customer context") as HTMLTextAreaElement).value).toBe("");
  });
});
