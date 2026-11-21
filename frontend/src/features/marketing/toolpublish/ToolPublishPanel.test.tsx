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

  it("a Framer kind with no usable channel says why it cannot go to Framer, and a kind with no tool at all says nothing", () => {
    const words = "This piece has no channel, so it cannot go to Framer. Make it again with the channel typed exactly as Comparison pages (New piece, Channel), or ask an admin.";
    api.view.mockReturnValue({ ...base, slot: null, tool: null, on: false, state: "none", words: null, note: words });
    const first = show();
    expect(screen.getByRole("status")).toHaveTextContent("This piece has no channel, so it cannot go to Framer.");
    first.unmount();
    api.view.mockReturnValue({ ...base, slot: null, tool: null, on: false, state: "none", words: null, note: null });
    const second = show();
    expect(second.container).toBeEmptyDOMElement();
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

  it("a video asks for the upload on our channel and the pasted link, and saves the link", async () => {
    api.view.mockReturnValue({ ...base, slot: "marketing.youtube_publish", tool: "YouTube video", state: "staged", words: "Upload on YouTube", detail_names: ["youtube_link"], can_edit_details: true, open_url: "https://www.youtube.com/@beacon", actions: [], note: "Upload the video on our YouTube channel, then paste its link here. The CRM uploads nothing." });
    api.save.mockResolvedValue({});
    show();
    expect(screen.getByText(/Upload the video on our YouTube channel, then paste its link below/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open our YouTube channel" })).toHaveAttribute("href", "https://www.youtube.com/@beacon");
    fireEvent.change(screen.getByLabelText("YouTube link"), { target: { value: "https://youtu.be/dQw4w9WgXcQ" } });
    fireEvent.click(screen.getByRole("button", { name: "Save these" }));
    await waitFor(() => expect(api.save).toHaveBeenCalledWith({ pieceId: "p1", data: { details: { youtube_link: "https://youtu.be/dQw4w9WgXcQ" } } }));
  });

  it("an approved piece the tool never started offers Create the draft now, and asks first", async () => {
    api.view.mockReturnValue({ ...base, state: "none", words: null, actions: [{ name: "create", label: "Create the draft now", confirm: "This starts the piece in LinkedIn post now, as if it had just been approved. Nothing is posted or sent." }] });
    show();
    fireEvent.click(screen.getByRole("button", { name: "Create the draft now" }));
    expect(api.act).not.toHaveBeenCalled();
    expect(screen.getByText(/as if it had just been approved/)).toBeInTheDocument();
    const buttons = screen.getAllByRole("button", { name: "Create the draft now" });
    fireEvent.click(buttons[buttons.length - 1]);
    await waitFor(() => expect(api.act).toHaveBeenCalledWith({ pieceId: "p1", action: "create" }));
  });

  it("a Brevo draft shows its campaign number and a link that opens it in Brevo", () => {
    api.view.mockReturnValue({ ...base, slot: "marketing.email_publish", tool: "Brevo newsletter", state: "staged", words: "Draft in Brevo", url: null, details: { campaign_id: 62, campaign_url: "https://app.brevo.com/marketing-campaign/edit/62" }, actions: [] });
    show();
    expect(screen.getByText("Campaign #62")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open in Brevo" })).toHaveAttribute("href", "https://app.brevo.com/marketing-campaign/edit/62");
  });

  it("an older Brevo draft with no stored link still gets one, built from its campaign number", () => {
    api.view.mockReturnValue({ ...base, slot: "marketing.email_publish", tool: "Brevo newsletter", state: "staged", words: "Draft in Brevo", url: null, details: { campaign_id: 63 }, actions: [] });
    show();
    expect(screen.getByRole("link", { name: "Open in Brevo" })).toHaveAttribute("href", "https://app.brevo.com/marketing-campaign/edit/63");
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

  it("shows a Framer draft with its staging link and the FAQ note, hides the program's own details, and offers no button that makes it live", async () => {
    api.view.mockReturnValue({
      ...base, slot: "marketing.framer_publish", tool: "Framer (website)", state: "staged", words: "Draft in Framer", can_refresh: true, by_tool_only: true,
      details: { collection_id: "col-1", sent_slug: "a-page", framer: "draft", faq: "empty", faq_note: "The text has no ## FAQ section, so the FAQ field was left empty.", staging_url: "https://framer.com/projects/Beacon--abc", staging_words: "A draft in Framer: open it there" },
    });
    show();
    expect(screen.getByText("Draft in Framer")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "A draft in Framer: open it there" })).toHaveAttribute("href", "https://framer.com/projects/Beacon--abc");
    expect(screen.getByText(/makes it live there/)).toBeInTheDocument();
    expect(screen.getByText("The text has no ## FAQ section, so the FAQ field was left empty.")).toBeInTheDocument();
    expect(screen.queryByText(/collection_id|sent_slug|col-1/)).toBeNull();
    expect(screen.getByRole("button", { name: "Refresh status" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /post|live/i })).toBeNull();
  });

  it("shows a comparison page's Framer card without raw keys, with one human updated line and 'open it there' once", async () => {
    api.view.mockReturnValue({
      ...base, slot: "marketing.framer_comparison", tool: "Framer (website)", state: "staged", words: "Draft in Framer", detail_names: ["competitor"], note: "A draft in Framer: open it there.",
      details: { framer: "draft", competitor: "Rocketlane", updated_at: "2026-11-18T08:17:35.123456", research_notes: "Sources: https://example.com/a", staging_url: "https://framer.com/projects/Beacon--abc", staging_words: "A draft in Framer: open it there" },
    });
    show();
    expect(screen.queryByText(/updated_at|research_notes|Sources: https/)).toBeNull();
    expect(screen.getAllByText(/open it there/i)).toHaveLength(1);
    expect(screen.getByText(/Framer draft updated.*(18 Nov|Nov 18)/)).toBeInTheDocument();
    expect(screen.getAllByText(/Framer draft updated/)).toHaveLength(1);
    expect(screen.getByText(/Competitor: Rocketlane/)).toBeInTheDocument();
  });

  it("keeps the other tools' detail lines (Brevo test sent to, status): the labelled-only filter is for Framer cards only", () => {
    api.view.mockReturnValue({ ...base, slot: "marketing.email_publish", tool: "Brevo newsletter", state: "staged", words: "Draft in Brevo", details: { test_sent_to: "test@example.com", brevo_status: "draft", updated_at: "2026-11-18T08:17:35", item_id: "abc" }, actions: [] });
    show();
    expect(screen.getByText(/test_sent_to: test@example.com/)).toBeInTheDocument();
    expect(screen.getByText(/brevo_status: draft/)).toBeInTheDocument();
    expect(screen.queryByText(/updated_at/)).not.toBeInTheDocument();
    expect(screen.queryByText(/item_id/)).not.toBeInTheDocument();
  });

  it("says a Framer page edited in Framer will be overwritten if sent again, and that Live is when the check first saw it", async () => {
    api.view.mockReturnValue({ ...base, slot: "marketing.framer_publish", tool: "Framer (website)", state: "staged", words: "Draft in Framer", details: { framer: "edited in Framer" } });
    const first = show();
    expect(screen.getByText(/Edited in Framer\. Sending it again/)).toBeInTheDocument();
    first.unmount();
    api.view.mockReturnValue({ ...base, slot: "marketing.framer_publish", tool: "Framer (website)", state: "live", words: "Live on the website", url: "https://www.beacon.li/pillar/a-page", live_at: "2026-11-18T10:00:00", details: { framer: "live" } });
    show();
    expect(screen.getByRole("link", { name: "Open the live page" })).toHaveAttribute("href", "https://www.beacon.li/pillar/a-page");
    expect(screen.getByText(/first saw it live/)).toBeInTheDocument();
  });

  it("treats every Framer channel the same: a comparison page asks for its competitor and offers no button that makes it live", async () => {
    api.view.mockReturnValue({
      ...base, slot: "marketing.framer_comparison", tool: "Framer (Comparison pages)", state: "failed", words: "Not in Framer", note: "The page still needs the competitor's name before it goes to Framer.",
      detail_names: ["competitor"], can_edit_details: true, actions: [], can_refresh: false, by_tool_only: true, details: {},
    });
    show();
    expect(screen.getByLabelText("Competitor")).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("the competitor's name");
    expect(screen.queryByRole("button", { name: /post|live/i })).toBeNull();
  });
});
