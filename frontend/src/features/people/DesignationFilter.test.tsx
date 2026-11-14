import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it } from "vitest";

import { DesignationFilter } from "./DesignationFilter";
import { blankDesignation, designationParams } from "./designation";

let latest = blankDesignation;
function Harness() {
  const [value, setValue] = useState(blankDesignation);
  latest = value;
  return <DesignationFilter value={value} onChange={setValue} />;
}

describe("the designation filter", () => {
  it("is a text box: type words, press Enter, and the chip reads 'Designation contains ...'", () => {
    render(<Harness />);
    fireEvent.click(screen.getByRole("button", { name: /Designation/ }));
    const box = screen.getByRole("textbox", { name: "Designation contains" });
    fireEvent.change(box, { target: { value: "  vice president " } });
    fireEvent.keyDown(box, { key: "Enter" });
    expect(latest).toBe("vice president");
    expect(designationParams(latest)).toEqual({ designation_contains: "vice president" });
    expect(screen.getByRole("button", { name: /Designation contains vice president/ })).toBeInTheDocument();
  });

  it("clears with the x, and sends nothing when empty", () => {
    render(<Harness />);
    fireEvent.click(screen.getByRole("button", { name: /Designation/ }));
    const box = screen.getByRole("textbox", { name: "Designation contains" });
    fireEvent.change(box, { target: { value: "sales" } });
    fireEvent.keyDown(box, { key: "Enter" });
    fireEvent.click(screen.getByRole("button", { name: "Clear Designation filter" }));
    expect(latest).toBe("");
    expect(designationParams(latest)).toEqual({});
  });
});
