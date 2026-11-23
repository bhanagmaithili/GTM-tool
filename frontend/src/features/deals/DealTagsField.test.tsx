import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { DealTagsField } from "./DealTagsField";
import { tagFromText } from "./dealTags";

const known = ["Partner referral", "Renewal risk", "junk_marketing_lead", "engaged"];

function show(tags: string[], readOnly = false) {
  const onSave = vi.fn().mockResolvedValue(undefined);
  render(
    <TooltipProvider>
      <DealTagsField tags={tags} known={known} readOnly={readOnly} onSave={onSave} />
    </TooltipProvider>,
  );
  return onSave;
}

describe("A typed tag", () => {
  it("is tidied, keeps an existing spelling, and never takes a tag the CRM sets", () => {
    expect(tagFromText("  big   deal ", known)).toBe("big deal");
    expect(tagFromText("renewal RISK", known)).toBe("Renewal risk");
    expect(tagFromText("   ", known)).toBeNull();
    expect(tagFromText("Junk marketing lead", known)).toBeNull();
    expect(tagFromText("x".repeat(80), known)).toHaveLength(40);
  });
});

describe("Editing a deal's tags", () => {
  it("offers the tags other deals have, without the CRM's own", () => {
    show([]);
    fireEvent.click(screen.getByRole("button", { name: "Edit tags" }));
    expect(screen.getByLabelText("Partner referral")).toBeTruthy();
    expect(screen.getByLabelText("Renewal risk")).toBeTruthy();
    expect(screen.queryByLabelText("junk_marketing_lead")).toBeNull();
    expect(screen.queryByLabelText("engaged")).toBeNull();
  });

  it("adds a picked tag and a new one, keeping the CRM's tag on the deal", () => {
    const onSave = show(["junk_marketing_lead", "Renewal risk"]);
    fireEvent.click(screen.getByRole("button", { name: "Edit tags" }));
    fireEvent.click(screen.getByLabelText("Partner referral"));
    expect(onSave).toHaveBeenLastCalledWith(["junk_marketing_lead", "Renewal risk", "Partner referral"]);
    fireEvent.change(screen.getByLabelText("New tag"), { target: { value: "Board approved" } });
    fireEvent.click(screen.getByRole("button", { name: "Add" }));
    expect(onSave).toHaveBeenLastCalledWith(["junk_marketing_lead", "Renewal risk", "Board approved"]);
  });

  it("removes a tag", () => {
    const onSave = show(["Renewal risk", "Partner referral"]);
    fireEvent.click(screen.getByRole("button", { name: "Edit tags" }));
    fireEvent.click(screen.getByLabelText("Renewal risk"));
    expect(onSave).toHaveBeenLastCalledWith(["Partner referral"]);
  });

  it("is only a list for someone who can't edit", () => {
    show(["Renewal risk"], true);
    expect(screen.getByText("Renewal risk")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Edit tags" })).toBeNull();
  });
});
