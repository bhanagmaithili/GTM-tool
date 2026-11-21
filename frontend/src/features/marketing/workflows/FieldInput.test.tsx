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
