import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { MeRead, ProspectListItem } from "@/shared/api/generated/model";
import type { Selection } from "@/shared/lib/useRowSelection";
import { ProspectBulkBar } from "./ProspectBulkBar";

vi.mock("@/features/tags/tagNames", () => ({ tagNamesFor: async () => new Map() }));
vi.mock("@/features/tags/TagPicker", () => ({ TagPicker: () => null }));
vi.mock("./useRefreshProspects", () => ({ useRefreshProspects: () => vi.fn() }));
vi.mock("./ProspectBulkMore", () => ({ ProspectBulkMore: () => null }));
vi.mock("@/features/sequences/EnrollDialog", () => ({
  EnrollDialog: ({ resolve }: { resolve: () => Promise<string[]> }) => (
    <button type="button" onClick={() => void resolve()}>
      The sequence dialog
    </button>
  ),
}));

const resolve = vi.fn().mockResolvedValue([{ id: "p1" }]);
const selection = { count: 240, isAll: true, resolve, clear: vi.fn() } as unknown as Selection<ProspectListItem>;
const ae = { id: "u1", role: "ae", is_admin: false, impersonated_by: null } as unknown as MeRead;

describe("the bulk bar", () => {
  it("adds everyone selected to a sequence, reading all the matching ones", () => {
    render(<ProspectBulkBar selection={selection} options={undefined} team={undefined} me={ae} />);

    expect(screen.getByText("All 240 selected")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Add to a sequence" }));
    fireEvent.click(screen.getByRole("button", { name: "The sequence dialog" }));

    expect(resolve).toHaveBeenCalled();
  });

  it("isn't offered while viewing as someone", () => {
    render(<ProspectBulkBar selection={selection} options={undefined} team={undefined} me={{ ...ae, impersonated_by: "u2", view_only: true } as MeRead} />);

    expect(screen.queryByRole("button", { name: "Add to a sequence" })).not.toBeInTheDocument();
  });
});
