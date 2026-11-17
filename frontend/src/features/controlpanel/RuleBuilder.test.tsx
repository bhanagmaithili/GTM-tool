import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it } from "vitest";

import { RuleBuilder, formatRule, parseRule, type Condition } from "./RuleBuilder";

const FIELDS = ["utm_source", "utm_medium", "lead_type", "channel"];
const FIXED = { lead_type: ["demo_request", "contact_sales", "content_download"] };

function Harness({ start }: { start: Condition[] }) {
  const [value, setValue] = useState(start);
  return <><RuleBuilder value={value} onChange={setValue} fields={FIELDS} fixed={FIXED} /><output data-testid="rule">{formatRule(value)}</output></>;
}

describe("the Counted by rule builder", () => {
  it("reads and writes the field=a|b;field=c form", () => {
    expect(parseRule("utm_source=linkedin|reddit;utm_medium=paid")).toEqual([{ field: "utm_source", values: "linkedin|reddit" }, { field: "utm_medium", values: "paid" }]);
    expect(formatRule(parseRule(" utm_source = x | y ; "))).toBe("utm_source=x|y");
    expect(parseRule("")).toEqual([]);
    expect(formatRule([{ field: "", values: "a" }, { field: "channel", values: "" }])).toBe("");
  });

  it("offers only the fixed values of a field with a list, so a wrong one cannot be typed", () => {
    render(<Harness start={[{ field: "lead_type", values: "demo_request" }]} />);
    expect(screen.queryByLabelText(/Values of lead field/)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "contact_sales" }));
    expect(screen.getByTestId("rule").textContent).toBe("lead_type=demo_request|contact_sales");
    fireEvent.click(screen.getByRole("button", { name: "demo_request" }));
    expect(screen.getByTestId("rule").textContent).toBe("lead_type=contact_sales");
  });

  it("adds a second condition for 'and' and lets a free field take any-of values", () => {
    render(<Harness start={[{ field: "utm_source", values: "linkedin" }]} />);
    fireEvent.change(screen.getByLabelText("Values of lead field 1"), { target: { value: "linkedin|reddit" } });
    fireEvent.click(screen.getByRole("button", { name: "Add a condition (and)" }));
    expect(screen.getAllByText("Remove this condition")).toHaveLength(2);
    expect(screen.getByTestId("rule").textContent).toBe("utm_source=linkedin|reddit");
  });
});
