import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import type { DeletedProspect, ProspectHistoryEntry } from "@/shared/api/generated/model";
import { DeletedProspects } from "./DeletedProspects";

const rows: DeletedProspect[] = [
  { id: "p1", name: "Gail Gone", account_name: "Globex", actor: { id: "u1", name: "Sam Sdr" }, actor_name: null, via: "bulk", deleted_at: "2026-10-27T10:00:00Z" },
  { id: "p2", name: null, account_name: null, actor: null, actor_name: "Old Admin", via: "app", deleted_at: "2026-10-20T10:00:00Z" },
];
const history: ProspectHistoryEntry[] = [
  { occurred_at: "2026-10-27T10:00:00Z", actor: { id: "u1", name: "Sam Sdr" }, kind: "deleted", via: "bulk" },
  { occurred_at: "2026-10-01T10:00:00Z", actor: { id: "u2", name: "Uma Uploader" }, kind: "created", via: "upload" },
];
const listed = vi.fn();

vi.mock("@/shared/api/generated/prospects/prospects", () => ({
  useListDeletedProspects: (params?: { q?: string }) => {
    listed(params);
    return { isLoading: false, error: null, data: rows };
  },
  useGetProspectOptions: () => ({ data: undefined }),
  useGetProspectHistory: () => ({ isLoading: false, error: null, data: history }),
}));

describe("DeletedProspects", () => {
  it("lists who deleted each prospect, and opens its history", async () => {
    render(<DeletedProspects query="" />);

    expect(listed).toHaveBeenLastCalledWith(undefined);
    expect(screen.getByText("Gail Gone")).toBeInTheDocument();
    expect(screen.getByText("Globex · Deleted by Sam Sdr")).toBeInTheDocument();
    expect(screen.getByText("Bulk delete")).toBeInTheDocument();
    expect(screen.getByText("A prospect with no name")).toBeInTheDocument();
    expect(screen.getByText("Deleted by Old Admin")).toBeInTheDocument();

    await userEvent.click(screen.getAllByRole("button", { name: "History" })[0]);

    expect(screen.getByRole("dialog", { name: "Gail Gone" })).toBeInTheDocument();
    expect(screen.getByText("Sam Sdr deleted the prospect")).toBeInTheDocument();
    expect(screen.getByText("Uma Uploader added the prospect")).toBeInTheDocument();
    expect(screen.getByText("CSV upload")).toBeInTheDocument();
  });
});
