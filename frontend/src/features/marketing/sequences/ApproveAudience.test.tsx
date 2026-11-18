import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { ApproveAudience } from "./ApproveAudience";

describe("ApproveAudience", () => {
  it("is not ready until a motion and a persona are filled when an agent drafts the sequence", async () => {
    const onChange = vi.fn();
    render(<ApproveAudience motion={null} persona={null} needed onChange={onChange} />);
    expect(onChange).toHaveBeenLastCalledWith({ data: undefined, ready: false });
    expect(screen.getByText("Pick the motion and say who it is for, then Approve.")).toBeTruthy();
    await userEvent.selectOptions(screen.getByLabelText("Motion"), "M3");
    expect(onChange).toHaveBeenLastCalledWith({ data: { motion: "M3 SI partners" }, ready: false });
    await userEvent.type(screen.getByLabelText("Persona"), "SI alliance lead");
    expect(onChange).toHaveBeenLastCalledWith({ data: { motion: "M3 SI partners", persona: "SI alliance lead" }, ready: true });
    expect(screen.queryByText("Pick the motion and say who it is for, then Approve.")).toBeNull();
  });

  it("lists the five motions with the names the CRM already uses", () => {
    render(<ApproveAudience motion={null} persona={null} needed onChange={vi.fn()} />);
    expect(screen.getAllByRole("option").map((o) => o.textContent)).toEqual(["Pick the sales motion", "M1 Enterprise", "M2 Mid-market & SMB", "M3 SI partners", "M4 Support automation", "M5 Partners"]);
  });

  it("preselects the motion already written on the sequence and keeps its words", () => {
    const onChange = vi.fn();
    render(<ApproveAudience motion="M2 - mid-market, Tier 1" persona="Head of Implementation" needed onChange={onChange} />);
    expect((screen.getByLabelText("Motion") as HTMLSelectElement).value).toBe("M2");
    expect(onChange).toHaveBeenLastCalledWith({ data: { motion: "M2 - mid-market, Tier 1", persona: "Head of Implementation" }, ready: true });
  });

  it("does not preselect a letter that is not an M-number", () => {
    render(<ApproveAudience motion="B - SI partner leads" persona="x" needed onChange={vi.fn()} />);
    expect((screen.getByLabelText("Motion") as HTMLSelectElement).value).toBe("");
  });

  it("is ready without either when nobody's agent drafts the sequence, and sends nothing", () => {
    const onChange = vi.fn();
    render(<ApproveAudience motion={null} persona={null} needed={false} onChange={onChange} />);
    expect(onChange).toHaveBeenLastCalledWith({ data: undefined, ready: true });
    expect(screen.queryByText("Pick the motion and say who it is for, then Approve.")).toBeNull();
  });
});
