import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { ContentStep } from "@/shared/api/generated/model";
import { StepsEditor } from "./StepsEditor";
import { inheritedChannelLabel } from "./sequences";

let programs: { value: string; label: string; channels: string[] }[] = [];
vi.mock("@/shared/api/generated/tasks/tasks", () => ({ useListPrograms: () => ({ data: programs }) }));

const step = (kind: ContentStep["kind"], position: number): ContentStep => ({ id: `s${position}`, position, kind, label: null, user_id: null, offset_days: 7 });

describe("StepsEditor", () => {
  it("offers a Measure step and counts its days from when the piece is posted", () => {
    render(<StepsEditor steps={[step("publish", 1), step("measure", 2)]} team={[]} canEdit saving={false} onSave={vi.fn()} />);
    expect(screen.getByText("Days after it is posted")).toBeInTheDocument();
    expect(screen.getByText("Days after the period starts")).toBeInTheDocument();
    expect(screen.getAllByRole("option", { name: "Measure (after it is posted)" }).length).toBeGreaterThan(0);
  });

  it("names the channel a step inherits from its sequence", () => {
    programs = [{ value: "pillar", label: "Pillar", channels: ["Pillar pages (5)", "Blog"] }];
    render(<StepsEditor steps={[step("review", 1)]} team={[]} canEdit saving={false} onSave={vi.fn()} program="pillar" channel="Pillar pages (5)" />);
    expect(screen.getByRole("option", { name: "Pillar pages (5) - from sequence" })).toBeInTheDocument();
    programs = [];
  });

  it("says so when the sequence has no channel, and shows a step's own channel without 'from sequence'", () => {
    expect(inheritedChannelLabel(null)).toBe("No channel set");
    expect(inheritedChannelLabel("Blog")).toBe("Blog - from sequence");
    programs = [{ value: "pillar", label: "Pillar", channels: ["Blog"] }];
    render(<StepsEditor steps={[{ ...step("review", 1), channel: "Blog" }]} team={[]} canEdit saving={false} onSave={vi.fn()} program="pillar" channel={null} />);
    expect(screen.getByRole("option", { name: "No channel set" })).toBeInTheDocument();
    expect(screen.getByRole("combobox", { name: "Channel for this step" })).toHaveValue("Blog");
    expect(screen.queryByText(/from sequence/)).toBeNull();
    programs = [];
  });
});
