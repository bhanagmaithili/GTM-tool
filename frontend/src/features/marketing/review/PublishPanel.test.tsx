import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { ContentPieceDetail } from "@/shared/api/generated/model";

import { PublishPanel } from "./PublishPanel";
import type { PublishExtras } from "./publishApi";

vi.mock("@/shared/api/generated/content/content", () => ({ useRefreshContentPiecePublishStatus: () => ({ mutateAsync: vi.fn(), isPending: false }) }));
vi.mock("./publishApi", async (importOriginal) => ({ ...(await importOriginal<typeof import("./publishApi")>()), useSendContentPieceToWebsite: () => ({ mutateAsync: vi.fn(), isPending: false }) }));

type Publish = NonNullable<ContentPieceDetail["publish"]>;
const piece = (over: Partial<Publish> & Partial<PublishExtras>): ContentPieceDetail => {
  const publish = {
    state: "staged", slug: "what-is-it", meta_title: "Meta", meta_description: "Desc", target: "Pillar pages", targets: ["Pillar pages"], missing: [], staging_url: "https://staging.example.com/what-is-it", live_url: null, note: null,
    checked_at: null, can_edit_details: false, can_refresh: true, by_check_only: true, ...over,
  };
  return { id: "p1", publish } as unknown as ContentPieceDetail;
};
const run = vi.fn((action: () => Promise<unknown>) => action().then(() => undefined));

describe("PublishPanel on a staged page", () => {
  it("shows Not yet checked, and does not stop the page, when the gate is unchecked", () => {
    render(<PublishPanel piece={piece({ gate: "unchecked", gate_reason: "the audits are off", blocked: [] })} busy={false} run={run} />);
    expect(screen.getByRole("region", { name: "Staged - ready to go live" })).toBeInTheDocument();
    expect(screen.getByText(/Not yet checked: the audits are off\. You can still deploy it\./)).toBeInTheDocument();
    expect(screen.queryByText(/Blocked:/)).toBeNull();
  });

  it("shows Blocked with the finding, and not Not yet checked, when the gate is blocked", () => {
    render(<PublishPanel piece={piece({ gate: "blocked", blocked: ["a claim is unsupported"] })} busy={false} run={run} />);
    expect(screen.getByText(/Not ready to go live\. Blocked: a claim is unsupported/)).toBeInTheDocument();
    expect(screen.queryByText(/Not yet checked/)).toBeNull();
  });

  it("shows neither line when the gate is assured", () => {
    render(<PublishPanel piece={piece({ gate: "assured", blocked: [] })} busy={false} run={run} />);
    expect(screen.queryByText(/Blocked:/)).toBeNull();
    expect(screen.queryByText(/Not yet checked/)).toBeNull();
  });
});
