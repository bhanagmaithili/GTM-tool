import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { PostPanel } from "./PostPanel";

const api = vi.hoisted(() => ({ view: vi.fn() }));
vi.mock("@/shared/api/generated/content/content", () => ({
  useMarkContentPiecePosted: () => ({ mutateAsync: vi.fn() }),
  useListPieceFiles: () => ({ data: { files: [] } }),
  useGetContentPieceToolPublish: () => ({ data: api.view() }),
}));
vi.mock("./PublishPanel", () => ({ PublishPanel: () => <div>website panel</div> }));

const piece = (extra: Record<string, unknown> = {}) => ({ id: "p1", status: "approved", can_post: true, posted_at: null, posted_url: null, author: { name: "Harika" }, publish: null, ...extra }) as never;
const show = (p = piece()) => render(<PostPanel piece={p} busy={false} run={vi.fn()} />);

describe("PostPanel", () => {
  it("hides the by-hand box and says why while the tool reports on the piece (by_tool_only)", () => {
    api.view.mockReturnValue({ by_tool_only: true });
    show();
    expect(screen.queryByRole("button", { name: "Mark as posted" })).toBeNull();
    expect(screen.queryByText("Where it was posted (required)")).toBeNull();
    expect(screen.getByText(/goes out through its tool/i)).toBeInTheDocument();
  });

  it("is unchanged when the tool does not report (by_tool_only false or no answer)", () => {
    api.view.mockReturnValue({ by_tool_only: false });
    const first = show();
    expect(screen.getByRole("button", { name: "Mark as posted" })).toBeInTheDocument();
    first.unmount();
    api.view.mockReturnValue(undefined);
    show();
    expect(screen.getByRole("button", { name: "Mark as posted" })).toBeInTheDocument();
  });

  it("a page never gets the by-hand box, whatever the tool or the website section says", () => {
    api.view.mockReturnValue({ by_tool_only: false });
    show(piece({ kind: "page" }));
    expect(screen.queryByRole("button", { name: "Mark as posted" })).toBeNull();
    expect(screen.queryByText("Where it was posted (required)")).toBeNull();
    expect(screen.getByText(/never marked as posted by hand/i)).toBeInTheDocument();
  });

  it("a posted piece still shows where it was posted, whatever the tool says", () => {
    api.view.mockReturnValue({ by_tool_only: true });
    show(piece({ status: "posted", posted_url: "https://x.example/p", posted_at: "2026-11-17T10:00:00Z" }));
    expect(screen.getByText(/Posted/)).toBeInTheDocument();
    expect(screen.queryByText(/goes out through its tool/i)).toBeNull();
  });
});
