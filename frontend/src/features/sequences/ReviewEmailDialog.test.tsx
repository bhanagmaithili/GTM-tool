import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { ReviewEmailDialog } from "./ReviewEmailDialog";

const state = vi.hoisted(() => ({ senderEmail: "jacob@beacon.li" as string | null, stops: [] as string[] }));
const mutation = vi.hoisted(() => () => ({ isPending: false, mutate: vi.fn(), mutateAsync: vi.fn(), data: undefined }));

vi.mock("@/shared/api/generated/sequences/sequences", () => ({
  useDraftWithZippy: mutation,
  useEditStepEmail: mutation,
  useEstimateDrafts: mutation,
  useSendStepEmail: mutation,
  useSkipStep: mutation,
  useGetProspectSequences: () => ({
    data: {
      current: {
        sequence_id: "s1",
        sequence_name: "Outbound",
        sender: { id: "u1", name: "Jacob Rao" },
        sender_email: state.senderEmail,
        runs: [{ id: "r1", number: 1, kind: "email", subject: "Hello", body: "Words", can_edit: true, can_send: true, can_draft: false }],
      },
    },
  }),
}));
vi.mock("@/shared/api/generated/prospects/prospects", () => ({
  useGetProspect: () => ({ data: { email: "ada@acme.example" } }),
  useGetProspectReach: () => ({ data: { email: { live: true, reason: null } } }),
}));
vi.mock("@/features/reach/useMessageCheck", () => ({ useMessageCheck: () => ({ stops: state.stops, flags: [], fixes: [], fixed_text: null }) }));
vi.mock("./useRefreshSequences", () => ({ useRefreshSequences: () => vi.fn() }));

function show() {
  render(
    <TooltipProvider>
      <ReviewEmailDialog prospectId="p1" runId="r1" onClose={vi.fn()} />
    </TooltipProvider>,
  );
}

describe("a sequence step's email window", () => {
  beforeEach(() => {
    state.senderEmail = "jacob@beacon.li";
    state.stops = [];
  });

  it("says which of the sender's addresses it goes from", () => {
    show();
    // Drawn twice, top right and under the title, with one hidden at each width.
    expect(screen.getAllByText("Sending from").length).toBeGreaterThan(0);
    expect(screen.getAllByText("jacob@beacon.li").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Own email").length).toBeGreaterThan(0);
    expect(screen.getByRole("button", { name: /Send now/ })).toBeEnabled();
  });

  it("says so when the sender has no Gmail", () => {
    state.senderEmail = null;
    show();
    expect(screen.getAllByText("no address yet").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Jacob Rao's Gmail isn't connected.").length).toBeGreaterThan(0);
  });

  it("holds Send until what can't be read is fixed", () => {
    state.stops = ["It's one long block with no line breaks"];
    show();
    expect(screen.getByRole("alert")).toHaveTextContent("one long block");
    expect(screen.getByRole("button", { name: /Send now/ })).toBeDisabled();
  });
});
