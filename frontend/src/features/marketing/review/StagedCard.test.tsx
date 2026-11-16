import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { ContentPieceDetail } from "@/shared/api/generated/model";

import { StagedCard } from "./StagedCard";

const api = vi.hoisted(() => ({ refresh: vi.fn() }));
vi.mock("@/shared/api/generated/content/content", () => ({ useRefreshContentPiecePublishStatus: () => ({ mutateAsync: api.refresh, isPending: false }) }));

type Publish = NonNullable<ContentPieceDetail["publish"]>;
const publish = (over: Partial<Publish> = {}): Publish => ({
  state: "staged", slug: "what-is-it", meta_title: "Meta", meta_description: "Desc", target: "Pillar pages", targets: ["Pillar pages"], missing: [], staging_url: "https://staging.example.com/what-is-it", live_url: null, note: null,
  checked_at: null, can_edit_details: false, can_refresh: true, by_check_only: true, ...over,
});
const run = vi.fn((action: () => Promise<unknown>) => action().then(() => undefined));

describe("StagedCard", () => {
  beforeEach(() => vi.clearAllMocks());

  it("shows Staged - ready to go live with the staged page link, a Staged chip and Refresh status", async () => {
    api.refresh.mockResolvedValue({});
    render(<StagedCard pieceId="p1" publish={publish()} busy={false} run={run} />);
    expect(screen.getByRole("region", { name: "Staged - ready to go live" })).toBeInTheDocument();
    expect(screen.getByText("Staged")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open the staged page" })).toHaveAttribute("href", "https://staging.example.com/what-is-it");
    expect(screen.queryByText(/Promote/)).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Refresh status" }));
    expect(api.refresh).toHaveBeenCalledWith({ pieceId: "p1" });
  });

  it("shows a Live chip and the live link, with no Refresh status, once the website shows it live", () => {
    render(<StagedCard pieceId="p1" publish={publish({ state: "live", live_url: "https://www.example.com/what-is-it", can_refresh: false })} busy={false} run={run} />);
    expect(screen.getByText("Live")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open the live page" })).toHaveAttribute("href", "https://www.example.com/what-is-it");
    expect(screen.queryByRole("button", { name: "Refresh status" })).toBeNull();
  });
});
