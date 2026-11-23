import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { NewPieceDialog } from "./NewPieceDialog";

const api = vi.hoisted(() => ({ create: vi.fn(), details: vi.fn() }));
vi.mock("@/shared/api/generated/content/content", () => ({
  useCreateContentPiece: () => ({ mutateAsync: api.create, isPending: false }),
  useChangeContentPieceToolDetails: () => ({ mutateAsync: api.details, isPending: false }),
  useGetContentApprovalSettings: () => ({ data: { approvers: {} } }),
}));

describe("NewPieceDialog subject line", () => {
  beforeEach(() => {
    api.create.mockReset().mockResolvedValue({ id: "p1" });
    api.details.mockReset().mockResolvedValue({});
  });

  it("a newsletter has an optional Subject line, saved as the piece's subject detail", async () => {
    const made = vi.fn();
    render(<NewPieceDialog team={[]} onClose={vi.fn()} onMade={made} />);
    expect(screen.queryByLabelText(/Subject line/)).not.toBeInTheDocument(); // not for a post
    fireEvent.change(screen.getByLabelText("Kind"), { target: { value: "newsletter" } });
    fireEvent.change(screen.getByLabelText("Title"), { target: { value: "November news" } });
    fireEvent.change(screen.getByLabelText(/Subject line/), { target: { value: "What changed in November" } });
    fireEvent.click(screen.getByRole("button", { name: "Start draft" }));
    await waitFor(() => expect(made).toHaveBeenCalledWith("p1"));
    expect(api.details).toHaveBeenCalledWith({ pieceId: "p1", data: { details: { subject: "What changed in November" } } });
  });

  it("with no subject typed nothing extra is saved, and a failed subject save does not lose the draft", async () => {
    const made = vi.fn();
    render(<NewPieceDialog team={[]} onClose={vi.fn()} onMade={made} />);
    fireEvent.change(screen.getByLabelText("Kind"), { target: { value: "newsletter" } });
    fireEvent.change(screen.getByLabelText("Title"), { target: { value: "November news" } });
    fireEvent.click(screen.getByRole("button", { name: "Start draft" }));
    await waitFor(() => expect(made).toHaveBeenCalled());
    expect(api.details).not.toHaveBeenCalled();
    made.mockReset();
    api.details.mockRejectedValue(new Error("no"));
    fireEvent.change(screen.getByLabelText(/Subject line/), { target: { value: "S" } });
    fireEvent.click(screen.getByRole("button", { name: "Start draft" }));
    await waitFor(() => expect(made).toHaveBeenCalledWith("p1"));
  });
});
