import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { DesignationFilter } from "./DesignationFilter";
import { blankDesignation, designationParams, type DesignationValue } from "./designation";

const api = vi.hoisted(() => ({ list: vi.fn() }));
vi.mock("@/shared/api/generated/prospects/prospects", () => ({ listDesignations: api.list }));

let latest: DesignationValue = blankDesignation;
function Harness() {
  const [value, setValue] = useState<DesignationValue>(blankDesignation);
  latest = value;
  return <DesignationFilter value={value} onChange={setValue} />;
}
const show = () =>
  render(
    <QueryClientProvider client={new QueryClient()}>
      <Harness />
    </QueryClientProvider>,
  );

describe("the designation filter", () => {
  beforeEach(() => {
    api.list.mockReset();
    api.list.mockResolvedValue([
      { title: "Vice President, Sales", people: 5 },
      { title: "VP Marketing", people: 2 },
    ]);
  });

  it("lists the titles with how many people, and ticking one picks that exact title", async () => {
    show();
    fireEvent.click(screen.getByRole("button", { name: /Designation/ }));
    fireEvent.click(await screen.findByRole("menuitemcheckbox", { name: /VP Marketing/ }));
    expect(latest).toEqual({ titles: ["VP Marketing"], contains: "" });
    expect(designationParams(latest)).toEqual({ designation: ["VP Marketing"] });
  });

  it("Select all keeps the typed words as one rule, and the rule can be removed", async () => {
    show();
    fireEvent.click(screen.getByRole("button", { name: /Designation/ }));
    fireEvent.change(screen.getByLabelText("Search Designation"), { target: { value: "vice president" } });
    fireEvent.click(await screen.findByRole("button", { name: /Select all 2 titles with “vice president” \(7 people\)/ }));
    expect(latest.contains).toBe("vice president");
    expect(designationParams(latest)).toEqual({ designation_contains: "vice president" });
    fireEvent.click(screen.getByRole("button", { name: /Remove the rule/ }));
    expect(latest).toEqual(blankDesignation);
  });
});
