import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { MakeLive } from "./MakeLive";

const api = vi.hoisted(() => ({ mark: vi.fn(async () => ({})), copy: vi.fn(async () => true) }));
vi.mock("@/shared/api/generated/content/content", () => ({ useMarkContentPiecePosted: () => ({ mutateAsync: api.mark, isPending: false }), useListPieceFiles: () => ({ data: { files: [{ id: "11111111-2222-3333-4444-555555555555", name: "cover.png" }] } }) }));
vi.mock("../toolpublish/copyText", async (load) => ({ ...(await load<object>()), copyText: api.copy }));

const piece = (extra: Record<string, unknown> = {}) => ({ id: "p1", kind: "post", channel: "LinkedIn company page", body: "We are at **Encore**.", status: "approved", ...extra }) as never;
const run = vi.fn(async (action: () => Promise<unknown>) => void (await action()));
const show = (p = piece()) => render(<MakeLive piece={p} busy={false} run={run} />);

describe("Make live: three steps", () => {
  beforeEach(() => vi.clearAllMocks());

  it("shows the steps in order, copies plain text and markdown, and links to where to post", async () => {
    show();
    expect(screen.getByText("1. Copy the text")).toBeInTheDocument();
    expect(screen.getByText("2. Open where to post")).toBeInTheDocument();
    expect(screen.getByText("3. Say where it is now")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Copy text" }));
    expect(api.copy).toHaveBeenLastCalledWith("We are at Encore.");
    await userEvent.click(screen.getByRole("button", { name: "Copy as markdown" }));
    expect(api.copy).toHaveBeenLastCalledWith("We are at **Encore**.");
    expect(screen.getByRole("link", { name: "Open the LinkedIn post box" })).toHaveAttribute("href", expect.stringContaining("linkedin.com"));
  });

  it("a public link is needed to mark it posted, and starts the measure", async () => {
    show();
    const button = screen.getByRole("button", { name: "Mark as posted" });
    expect(button).toBeDisabled();
    expect(screen.getByText("Starts the 14-day measure.")).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Where it was posted (required)"), "https://www.linkedin.com/posts/x1");
    await userEvent.click(button);
    expect(api.mark).toHaveBeenCalledWith({ pieceId: "p1", data: { url: "https://www.linkedin.com/posts/x1", how: "link" } });
  });

  it("a newsletter can be marked sent from Brevo with its send date, and says what starts the measure", async () => {
    show(piece({ kind: "newsletter", channel: "Newsletter" }));
    await userEvent.click(screen.getByLabelText("Sent from Brevo"));
    expect(screen.getByText(/counts from that date/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Mark as posted" }));
    expect(api.mark).toHaveBeenCalledWith({ pieceId: "p1", data: { how: "brevo", sent_on: expect.stringMatching(/^\d{4}-\d{2}-\d{2}$/) } });
  });

  it("No link is an explicit choice that says no measure starts; Sent from Brevo is offered to a newsletter only", async () => {
    show();
    expect(screen.queryByLabelText("Sent from Brevo")).toBeNull();
    await userEvent.click(screen.getByLabelText("No link"));
    expect(screen.getByText(/measure does not start/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Mark as posted" }));
    expect(api.mark).toHaveBeenCalledWith({ pieceId: "p1", data: { how: "no_link" } });
  });

  it("says plainly when the destination is only the tool's general site", () => {
    show(piece({ kind: "listing", channel: "G2" }));
    expect(screen.getByRole("link", { name: "Open the G2 listing editor" })).toBeInTheDocument();
    expect(screen.getByText(/Pick the product listing there/)).toBeInTheDocument();
  });
});
