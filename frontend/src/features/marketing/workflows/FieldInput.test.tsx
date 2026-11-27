import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { WorkflowField } from "@/shared/api/generated/model";
import { FieldInput } from "./FieldInput";

const field = (options: { value: string; label: string; disabled?: boolean }[]) => ({ key: "checker", label: "Checker", kind: "dropdown", options, required: false, inactive: false }) as unknown as WorkflowField;

describe("FieldInput dropdown", () => {
  it("shows a greyed choice that already says why with that wording, not a second suffix", () => {
    render(<FieldInput field={field([{ value: "long", label: "Long-form checker" }, { value: "social", label: "Social checker (not built yet)", disabled: true }, { value: "none", label: "None" }])} value="long" onChange={() => {}} people={[]} />);
    const social = screen.getByRole("option", { name: "Social checker (not built yet)" }) as HTMLOptionElement;
    expect(social.disabled).toBe(true);
    expect(screen.getByRole("option", { name: "Long-form checker" })).not.toBeDisabled();
  });

  it("still says '(not available yet)' on a greyed choice that gave no reason of its own", () => {
    render(<FieldInput field={field([{ value: "auto", label: "Post automatically", disabled: true }])} value="" onChange={() => {}} people={[]} />);
    expect(screen.getByRole("option", { name: "Post automatically (not available yet)" })).toBeDisabled();
  });
});

describe("FieldInput research sources", () => {
  const sources = { key: "sources", label: "Sources", kind: "multi", options: [{ value: "Search Console queries", label: "Search Console queries" }, { value: "Approved facts", label: "Approved facts" }], required: false, inactive: false } as unknown as WorkflowField;
  it("says under each source what the data is and where it comes from, tied to its tick box", () => {
    render(<FieldInput field={sources} value={["Approved facts"]} onChange={() => {}} people={[]} />);
    expect(screen.getByText(/typed into Google before reaching beacon.li/)).toBeTruthy();
    expect(screen.getByRole("checkbox", { name: "Search Console queries" }).getAttribute("aria-describedby")).toBeTruthy();
    expect((screen.getByRole("checkbox", { name: "Approved facts" }) as HTMLInputElement).checked).toBe(true);
  });
  it("adds no help lines to another multi field", () => {
    render(<FieldInput field={{ ...sources, key: "send_by" } as unknown as WorkflowField} value={[]} onChange={() => {}} people={[]} />);
    expect(screen.queryByText(/typed into Google/)).toBeNull();
  });
});
