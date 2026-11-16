import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { ContentStep } from "@/shared/api/generated/model";
import { StepsEditor } from "./StepsEditor";

vi.mock("@/shared/api/generated/tasks/tasks", () => ({ useListPrograms: () => ({ data: [] }) }));

const step = (kind: ContentStep["kind"], position: number): ContentStep => ({ id: `s${position}`, position, kind, label: null, user_id: null, offset_days: 7 });

describe("StepsEditor", () => {
  it("offers a Measure step and counts its days from when the piece is posted", () => {
    render(<StepsEditor steps={[step("publish", 1), step("measure", 2)]} team={[]} canEdit saving={false} onSave={vi.fn()} />);
    expect(screen.getByText("Days after it is posted")).toBeInTheDocument();
    expect(screen.getByText("Days after the period starts")).toBeInTheDocument();
    expect(screen.getAllByRole("option", { name: "Measure (after it is posted)" }).length).toBeGreaterThan(0);
  });
});
