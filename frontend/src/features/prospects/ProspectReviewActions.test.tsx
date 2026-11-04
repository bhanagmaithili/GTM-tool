import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { Link, MemoryRouter, useLocation } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { reviewProspect } from "@/shared/api/generated/prospects/prospects";
import { TooltipProvider } from "@/shared/ui";
import { ProspectReviewActions } from "./ProspectReviewActions";

vi.mock("@/shared/api/generated/prospects/prospects", () => ({ reviewProspect: vi.fn() }));
vi.mock("@/shared/api/generated/accounts/accounts", () => ({ markAccountNotAFitByRep: vi.fn() }));
vi.mock("@/shared/api/generated/outreach/outreach", () => ({ previewStopForAccount: vi.fn(), stopForAccount: vi.fn() }));
const me = vi.hoisted(() => ({ current: { id: "u-sdr", is_admin: false, capabilities: [] as string[], impersonated_by: null as string | null } }));
vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: me.current }) }));

function Where() {
  return <p data-testid="where">{useLocation().pathname}</p>;
}

function renderInRow(props: { sdrId?: string | null; ownerId?: string | null; name?: string; account?: { id: string; name: string } } = { sdrId: "u-sdr" }) {
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <TooltipProvider>
        <MemoryRouter initialEntries={["/prospects"]}>
          <Link to="/prospects/p-1">
            Ana Stone
            <ProspectReviewActions prospectId="p-1" {...props} />
          </Link>
          <Where />
        </MemoryRouter>
      </TooltipProvider>
    </QueryClientProvider>,
  );
}

describe("ProspectReviewActions", () => {
  beforeEach(() => {
    vi.mocked(reviewProspect).mockReset().mockResolvedValue({ detail: "Approved" } as never);
    me.current = { id: "u-sdr", is_admin: false, capabilities: [], impersonated_by: null };
  });

  it("saves the decision and stays on the list, though the row is a link", async () => {
    renderInRow();
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(reviewProspect).toHaveBeenCalledWith("p-1", { decision: "approve" }));
    expect(screen.getByTestId("where")).toHaveTextContent("/prospects");
    expect(screen.getByTestId("where")).not.toHaveTextContent("/prospects/p-1");
  });

  it("asks before Replace spends credits, and nothing happens if they cancel", async () => {
    renderInRow();
    fireEvent.click(screen.getByRole("button", { name: "Replace" }));
    expect(reviewProspect).not.toHaveBeenCalled();
    expect(screen.getByText(/uses MoltSets credits/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(reviewProspect).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "Replace" }));
    fireEvent.click(screen.getByRole("button", { name: "Replace them" }));
    await waitFor(() => expect(reviewProspect).toHaveBeenCalledWith("p-1", { decision: "replace" }));
  });

  it("is for their AE, their SDR when there's no AE, and reviewers (spec 51.4)", () => {
    renderInRow({ sdrId: "u-sdr", ownerId: "someone-else" });
    expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
  });

  it("offers the AE the buttons when the prospect has no SDR", () => {
    renderInRow({ sdrId: null, ownerId: "u-sdr" });
    expect(screen.getByRole("button", { name: "Not a fit" })).toBeInTheDocument();
  });

  it("asks this person or the whole account, and why, before rejecting them with the reason", async () => {
    vi.mocked(reviewProspect).mockResolvedValue({ detail: "Rejected" } as never);
    renderInRow({ sdrId: "u-sdr", name: "Ana Stone", account: { id: "a-1", name: "Acme" } });
    fireEvent.click(screen.getByRole("button", { name: "Not a fit" }));
    expect(screen.getByText(/Their campaign is not ended/)).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: "The whole account" })).toBeInTheDocument();
    const mark = screen.getByRole("button", { name: "Mark them Not a fit" });
    expect(mark).toBeDisabled();
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "No services team" } });
    fireEvent.click(mark);
    await waitFor(() => expect(reviewProspect).toHaveBeenCalledWith("p-1", { decision: "reject", reason: "No services team" }));
  });

  it("doesn't offer them to someone viewing as a teammate", () => {
    me.current = { ...me.current, impersonated_by: "admin" };
    renderInRow();
    expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
  });
});
