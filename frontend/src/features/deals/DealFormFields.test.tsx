import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { emptyDealForm, missingFields } from "./dealForm";
import { DealFormFields } from "./DealFormFields";

const form = { ...emptyDealForm(undefined), name: "Mako – Partnership", account: { id: "a", name: "Mako" } as never, ae: "ae", sdr: "sdr", meetingDate: "2026-11-10" };

function fields(partner: boolean) {
  return render(<DealFormFields form={form} setForm={() => {}} options={undefined} team={[]} tried={false} stageLabel="Identified" accountPicker={<span>picker</span>} partner={partner} />);
}

describe("the new deal form", () => {
  it("asks Sales' meeting, source and marketing questions in Sales and leaves them out in Partnerships", () => {
    const sales = fields(false);
    for (const label of ["Meeting booked with", "Meeting booked from", "Referral or partner", "Marketing lead"]) expect(screen.getByText(label)).toBeInTheDocument();
    sales.unmount();
    fields(true);
    for (const label of ["Meeting booked with", "Meeting booked from", "Referral or partner", "Marketing lead"]) expect(screen.queryByText(label)).toBeNull();
    expect(screen.getByText("Deal name")).toBeInTheDocument();
  });

  it("doesn't hold a partner deal back for the fields it doesn't show", () => {
    expect(missingFields(form, "Identified")).toEqual(["meeting booked with", "meeting booked from"]);
    expect(missingFields(form, "Identified", undefined, true)).toEqual([]);
  });
});
