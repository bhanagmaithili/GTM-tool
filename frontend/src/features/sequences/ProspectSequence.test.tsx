import { render, screen } from "@testing-library/react";
import type { ReactElement } from "react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { ProspectDetail } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { ProspectSequence } from "./ProspectSequence";

let rows: unknown[] = [];
let sequences: { current: unknown; can_enroll: boolean } = { current: null, can_enroll: false };
const params = vi.fn();
vi.mock("./EnrollmentCard", () => ({ EnrollmentCard: () => <p>Their campaign card</p> }));
vi.mock("@/shared/api/generated/sequences/sequences", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/shared/api/generated/sequences/sequences")>()),
  useGetProspectSequences: () => ({ isLoading: false, data: { current: sequences.current, past: [], blocked: null, can_enroll: sequences.can_enroll, manual_email: null, earlier_ai_drafts: [], engagement: { emails_sent: 0, automatic_emails: 0, replies: 0, calls: 0, connected_calls: 0, linkedin: 0, last_touch_at: null } } }),
}));
vi.mock("@/shared/api/generated/timeline/timeline", () => ({
  useGetCampaignTimeline: (query: unknown) => {
    params(query);
    return { data: { rows } };
  },
}));

const show = (element: ReactElement) => render(element, { wrapper: ({ children }) => <MemoryRouter><TooltipProvider>{children}</TooltipProvider></MemoryRouter> });
const prospect = { id: "p1", name: "Jordan Vale" } as ProspectDetail;
const open = () => show(<ProspectSequence prospect={prospect} now={new Date("2026-11-01T12:00:00Z")} onCallStep={vi.fn()} onTouchStep={vi.fn()} />);

describe("ProspectSequence", () => {
  beforeEach(() => {
    rows = [];
    sequences = { current: null, can_enroll: false };
    params.mockClear();
  });

  it("shows this person's circles above the steps", () => {
    rows = [{ prospect_id: "p1", name: "Jordan Vale", title: null, earlier: 0, current: null, touches: [{ number: 1, channel: "email", state: "positive", at: "2026-10-12T09:00:00Z", step_name: "First email", by: null, first_line: null, reply_label: "Interested", reply_summary: null, activity_id: null }] }];
    open();

    expect(params).toHaveBeenCalledWith({ prospect_id: ["p1"] });
    expect(screen.getByRole("region", { name: "Every touch" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /^Touch 1, Email, Interested/ })).toBeInTheDocument();
  });

  it("leaves them out for someone with no touches", () => {
    rows = [{ prospect_id: "p1", name: "Jordan Vale", title: null, earlier: 0, current: null, touches: [] }];
    open();

    expect(screen.queryByRole("region", { name: "Every touch" })).not.toBeInTheDocument();
  });

  it("lets you add them to your own campaign while only someone else's is running", () => {
    sequences = { current: { id: "e1" }, can_enroll: true };
    open();

    expect(screen.getByText("Their campaign card")).toBeInTheDocument();
    expect(screen.getByText("Someone else has them in a campaign. You can add them to your own.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Add to a sequence/ })).toBeInTheDocument();
  });

  it("offers no add while your own campaign with them is running", () => {
    sequences = { current: { id: "e1" }, can_enroll: false };
    open();

    expect(screen.getByText("Their campaign card")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Add to a sequence/ })).toBeNull();
  });
});
