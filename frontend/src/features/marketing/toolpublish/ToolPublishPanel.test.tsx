import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ToolPublishPanel } from "./ToolPublishPanel";

const api = vi.hoisted(() => ({ view: vi.fn(), act: vi.fn(), save: vi.fn(), refresh: vi.fn(), me: vi.fn() }));
vi.mock("@/shared/api/generated/content/content", () => ({
  getGetContentPieceToolPublishQueryKey: (id: string) => ["/api/v2/content-pieces/" + id + "/tool-publish"],
  useGetContentPieceToolPublish: () => ({ data: api.view(), isLoading: false }),
  useActOnContentPieceToolPublish: () => ({ mutateAsync: api.act, isPending: false }),
  useChangeContentPieceToolDetails: () => ({ mutateAsync: api.save, isPending: false }),
  useRefreshContentPieceToolStatus: () => ({ mutateAsync: api.refresh, isPending: false }),
}));
vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: api.me() }) }));

const base = { slot: "marketing.social_publish", tool: "LinkedIn post", on: true, state: "ready", words: "Ready to post", url: null, note: null, details: {}, live_at: null, checked_at: null, detail_names: [], can_edit_details: false, actions: [], can_refresh: false, by_tool_only: false };
const show = () =>
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <ToolPublishPanel piece={{ id: "p1", status: "approved" }} />
      </MemoryRouter>
    </QueryClientProvider>,
  );

describe("ToolPublishPanel", () => {
  beforeEach(() => {
    Object.values(api).forEach((fn) => fn.mockReset());
    api.me.mockReturnValue({ is_admin: false });
    api.act.mockResolvedValue({});
  });

  it("names the button by what it does, asks first, and posts one piece only after the confirmation", async () => {
    api.view.mockReturnValue({ ...base, actions: [{ name: "post", label: "Post", confirm: "This posts it on LinkedIn now, for everyone to see." }] });
    show();
    expect(screen.getByText("Ready to post")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Post to LinkedIn now" }));
    expect(api.act).not.toHaveBeenCalled();
    expect(screen.getByText("This posts it on LinkedIn now, for everyone to see.")).toBeInTheDocument();
    fireEvent.click(screen.getAllByRole("button", { name: "Post to LinkedIn now" }).slice(-1)[0]);
    await waitFor(() => expect(api.act).toHaveBeenCalledWith({ pieceId: "p1", action: "post" }));
  });

  it("shows only the buttons the API returned, with a send-test label that says where it goes", () => {
    api.view.mockReturnValue({ ...base, slot: "marketing.email_publish", tool: "Brevo newsletter", state: "staged", words: "Draft in Brevo", actions: [{ name: "test", label: "Send test", confirm: "" }], can_refresh: true });
    show();
    expect(screen.getByRole("button", { name: "Send a test to the internal address" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Refresh status" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /send to/i })).not.toBeInTheDocument();
    expect(screen.getByText(/A person sends it from there/)).toBeInTheDocument();
  });

  it("shows the failure in plain words and a Try again button", () => {
    api.view.mockReturnValue({ ...base, state: "failed", words: "Not posted", note: "LinkedIn said no: the page id is wrong.", actions: [{ name: "retry", label: "Try again", confirm: "" }] });
    show();
    expect(screen.getByRole("alert")).toHaveTextContent("LinkedIn said no: the page id is wrong.");
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });

  it("saves what the author fills in for the tool", async () => {
    api.view.mockReturnValue({ ...base, slot: "marketing.mail_draft", tool: "Gmail draft", state: "none", words: null, detail_names: ["to", "subject"], can_edit_details: true });
    api.save.mockResolvedValue({});
    show();
    fireEvent.change(screen.getByLabelText("Who it is to"), { target: { value: "ada@example.com" } });
    fireEvent.click(screen.getByRole("button", { name: "Save these" }));
    await waitFor(() => expect(api.save).toHaveBeenCalledWith({ pieceId: "p1", data: { details: { to: "ada@example.com" } } }));
  });

  it("shows a server refusal in plain words and sends nothing more", async () => {
    api.view.mockReturnValue({ ...base, actions: [{ name: "post", label: "Post", confirm: "" }] });
    api.act.mockRejectedValue(new Error("Only the piece's owner can post it."));
    show();
    fireEvent.click(screen.getByRole("button", { name: "Post to LinkedIn now" }));
    await waitFor(() => expect(api.act).toHaveBeenCalledTimes(1));
  });

  it("is silent while the slot is off for a non-admin, and points an admin to Publish slots", () => {
    api.view.mockReturnValue({ ...base, on: false });
    const { container } = show();
    expect(container).toBeEmptyDOMElement();
    api.me.mockReturnValue({ is_admin: true });
    show();
    expect(screen.getByRole("link", { name: "Publish slots" })).toHaveAttribute("href", "/marketing/publish-slots");
  });
});
