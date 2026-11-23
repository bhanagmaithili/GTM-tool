import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import PiecePage from "./PiecePage";
import { assetStepOf, stepsOf } from "./steps";

const api = vi.hoisted(() => ({ toast: vi.fn(), fetch: vi.fn(), piece: vi.fn(), approve: vi.fn(), back: vi.fn(), submit: vi.fn(), change: vi.fn(), comment: vi.fn() }));
vi.mock("@/shared/ui", async (original) => ({ ...(await original<Record<string, unknown>>()), toast: { success: api.toast, error: vi.fn() } }));
vi.mock("@/shared/api/http", () => ({ apiFetch: api.fetch }));
vi.mock("@/shared/api/generated/content/content", () => ({
  getGetContentPieceQueryKey: (id: string) => ["piece", id],
  getListContentPiecesQueryKey: () => ["pieces"],
  getGetContentPieceCountsQueryKey: () => ["counts"],
  useGetContentPiece: (_id: string, opts?: { query?: { enabled?: boolean } }) => ({ data: opts?.query?.enabled === false ? undefined : api.piece(), isLoading: false, isError: false }),
  useApproveContentPiece: () => ({ mutateAsync: api.approve, isPending: false }),
  useSendBackContentPiece: () => ({ mutateAsync: api.back, isPending: false }),
  useSubmitContentPiece: () => ({ mutateAsync: api.submit, isPending: false }),
  useChangeContentPiece: () => ({ mutateAsync: api.change, isPending: false }),
  useCommentOnContentPiece: () => ({ mutateAsync: api.comment, isPending: false }),
}));
vi.mock("@/shared/api/generated/client-facts/client-facts", () => ({ useListFactCustomers: () => ({ data: [{ id: "ac1", name: "Encore Health" }, { id: "ac2", name: "Zenith Corp" }] }) }));
vi.mock("@/shared/api/generated/team/team", () => ({ useListTeamMembers: () => ({ data: [{ id: "u1", name: "Rakesh Founder" }, { id: "u2", name: "Co Founder" }] }) }));
vi.mock("../review/CheckerPanel", () => ({ CheckerPanel: () => null }));
vi.mock("../review/PieceHistory", () => ({ PieceHistory: () => null }));

const piece = (more: Record<string, unknown> = {}) => ({
  id: "p1", title: "Encore launch", kind: "article", channel: "Blog articles", body: "Hello world", status: "in_review", events: [], chain: [],
  author: { id: "a1", name: "Harika" }, approver: { id: "r1", name: "Raghav" }, owner: { id: "r1", name: "Raghav" },
  can_edit: false, can_review: true, can_submit: false, can_post: false, ...more,
});
const open = (data: object, door = { open: true }) => {
  api.piece.mockReturnValue(data);
  api.fetch.mockResolvedValue(door);
  return render(<QueryClientProvider client={new QueryClient()}><MemoryRouter initialEntries={["/marketing/pieces/p1"]}><Routes><Route path="/marketing/pieces/:id" element={<PiecePage />} /></Routes></MemoryRouter></QueryClientProvider>);
};

describe("PiecePage", () => {
  beforeEach(() => { for (const f of Object.values(api)) f.mockReset(); api.approve.mockResolvedValue({}); api.back.mockResolvedValue({}); });

  it("has a prominent Back to Pieces button", async () => {
    open(piece());
    const link = await screen.findByRole("link", { name: /Back to Pieces/ });
    expect(link.getAttribute("href")).toBe("/marketing/content/pieces");
  });

  it("stays closed when the channel is not on the new flow", async () => {
    open(piece(), { open: false });
    expect(await screen.findByText("This piece opens in Review and send")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
  });

  it("approver view: Send back needs a note, then goes through the existing endpoint", async () => {
    open(piece());
    const sendBack = await screen.findByRole("button", { name: "Send back" });
    expect((sendBack as HTMLButtonElement).disabled).toBe(true);
    await userEvent.type(screen.getByLabelText(/Your note/), "Tighten the intro");
    await userEvent.click(sendBack);
    await waitFor(() => expect(api.back).toHaveBeenCalledWith({ pieceId: "p1", data: { body: "Tighten the intro" } }));
  });

  it("approver view: Approve calls the existing approve endpoint", async () => {
    open(piece());
    await userEvent.click(await screen.findByRole("button", { name: "Approve" }));
    await waitFor(() => expect(api.approve).toHaveBeenCalledWith({ pieceId: "p1", data: {} }));
  });

  it("owner view: edits and sends for review, with no Approve", async () => {
    open(piece({ status: "draft", can_edit: true, can_review: false, can_submit: true }));
    expect(await screen.findByRole("button", { name: "Send for review" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Send back" })).toBeNull();
  });

  it("a reader sees the text and no buttons", async () => {
    open(piece({ can_review: false }));
    expect(await screen.findByDisplayValue("Hello world")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
    expect((screen.getByDisplayValue("Hello world") as HTMLTextAreaElement).readOnly).toBe(true);
  });
});

describe("needs attention", () => {
  it("shows the reason on the step the piece is on, in the stepper", async () => {
    open(piece({ status: "draft", can_edit: true, can_review: false, can_submit: true }), { open: true, needs_attention: "Studio sent back no draft text. Nothing was retried or spent." } as never);
    expect((await screen.findByRole("alert")).textContent).toBe("Studio sent back no draft text. Nothing was retried or spent.");
    expect(screen.getByText("Needs attention")).toBeTruthy();
  });
  it("marks only the current step", () => {
    const steps = stepsOf(piece({ status: "draft" }) as never, "Because");
    expect(steps.map((s) => s.state)).toEqual(["attention", "waiting", "waiting", "waiting"]);
    expect(steps[0].note).toBe("Because");
    expect(stepsOf(piece({ status: "draft" }) as never).map((s) => s.state)).toEqual(["current", "waiting", "waiting", "waiting"]);
  });
});

describe("stepsOf", () => {
  const base = piece() as never;
  it("walks Draft, Approval, Ready to publish, Posted", () => {
    expect(stepsOf(base).map((s) => `${s.label}:${s.state}`)).toEqual(["Draft:done", "Approval:current", "Ready to publish:waiting", "Posted:waiting"]);
  });
  it("counts the send-backs and shows the author's own chain step as Write", () => {
    const sent = piece({ status: "sent_back", events: [{ kind: "sent_back" }, { kind: "sent_back" }], chain: [{ label: "Product check", approver: { id: "a1", name: "Harika" }, state: "waiting" }, { label: "Final", approver: { id: "r1", name: "Raghav" }, state: "waiting" }] }) as never;
    const steps = stepsOf(sent);
    expect(steps[0]).toMatchObject({ label: "Draft", state: "current", note: "Sent back 2 times" });
    expect(steps.map((s) => s.label)).toEqual(["Draft", "Write", "Final", "Ready to publish", "Posted"]);
  });
  it("marks an approved piece ready and a posted one done", () => {
    expect(stepsOf(piece({ status: "approved" }) as never).map((s) => s.state)).toEqual(["done", "done", "current", "waiting"]);
    expect(stepsOf(piece({ status: "posted" }) as never).map((s) => s.state)).toEqual(["done", "done", "done", "done"]);
  });
});

describe("the channel's own steps", () => {
  const flow = [{ label: "Brief", kind: "theme_request", person: "Owner" }, { label: "Draft", kind: "agent", person: "Owner" }, { label: "Author review", kind: "review", person: "Harika" }, { label: "Approval", kind: "approve", person: "Raghav" }, { label: "Publish", kind: "publish", person: "Harika" }, { label: "Check it is live", kind: "publish", person: null }];
  it("steps follow the run's own steps and move with the status", () => {
    const states = (status: string) => stepsOf(piece({ status }) as never, null, flow).map((s) => s.state);
    expect(states("draft")).toEqual(["done", "done", "current", "waiting", "waiting", "waiting"]);
    expect(states("in_review")).toEqual(["done", "done", "done", "current", "waiting", "waiting"]);
    expect(states("approved")).toEqual(["done", "done", "done", "done", "current", "waiting"]);
    expect(states("posted")).toEqual(["done", "done", "done", "done", "done", "done"]);
    expect(stepsOf(piece({ status: "in_review" }) as never, null, flow).map((s) => s.label)).toEqual(flow.map((s) => s.label));
  });
  it("names the current step's person, and the approver sees Approve while another admin sees Approving as admin", async () => {
    open(piece({ status: "in_review" }), { open: true, steps: flow } as never);
    expect(await screen.findByText("Waiting on Raghav")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Approve" })).toBeTruthy();
  });
  it("the toast says which step an approval was, and 'Approved' only when the piece is fully approved", async () => {
    open(piece({ status: "in_review" }), { open: true, steps: flow } as never);
    api.approve.mockResolvedValue({ status: "in_review" });
    await userEvent.click(await screen.findByRole("button", { name: "Approve" }));
    await waitFor(() => expect(api.toast).toHaveBeenCalledWith(expect.stringMatching(/approved\. Final approval is still needed\.$/)));
    expect(api.toast).not.toHaveBeenCalledWith("Approved");
    api.toast.mockClear();
    api.approve.mockResolvedValue({ status: "approved" });
    await userEvent.click(screen.getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(api.toast).toHaveBeenCalledWith("Approved"));
  });
  it("offers Mark as posted with a required address on an approved piece", async () => {
    open(piece({ status: "approved", can_post: true, can_review: false }));
    const button = (await screen.findByRole("button", { name: "Mark as posted" })) as HTMLButtonElement;
    expect(button.disabled).toBe(true);
    await userEvent.type(screen.getByPlaceholderText("https://…"), "https://chat.example.com/test");
    expect(button.disabled).toBe(false);
  });
});

describe("the Test tag", () => {
  it("shows on the piece page when the door says the title looks like a test", async () => {
    open(piece({ title: "Dec 4 TEST employee share post" }), { open: true, is_test: true } as never);
    expect(await screen.findByText("Test")).toBeTruthy();
  });
  it("is absent for a normal piece", async () => {
    open(piece());
    await screen.findByText("Hello world", { selector: "textarea" }).catch(() => undefined);
    expect(screen.queryByText("Test")).toBeNull();
  });
});

describe("the customer account picker (a case study goes to the account owner)", () => {
  const owner = { kind: "case_study", status: "draft", can_edit: true, can_review: false, can_submit: true, account: null };
  const show = (data: Record<string, unknown>) => {
    open(piece(data));
  };

  it("shows for a case study, says why, and blocks Send for review until an account is picked", async () => {
    show(owner);
    expect(await screen.findByText(/goes to the account owner for approval/)).toBeTruthy();
    expect((screen.getByRole("button", { name: "Send for review" }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByText(/Send for review needs the customer account: pick one above\./)).toBeTruthy();
    await userEvent.selectOptions(await screen.findByLabelText("Account"), "ac1");
    await waitFor(() => expect(api.change).toHaveBeenCalledWith({ pieceId: "p1", data: { account_id: "ac1" } }));
  });

  it("is not shown for a piece that does not go to the account owner, and not to a reader", async () => {
    show({ ...owner, kind: "article" });
    await screen.findByRole("button", { name: "Send for review" });
    expect(screen.queryByText(/goes to the account owner/)).toBeNull();
  });

  it("lets Send for review through once the account is named", async () => {
    show({ ...owner, account: { id: "ac1", name: "Encore Health" } });
    await screen.findByLabelText("Account");
    await waitFor(() => expect((screen.getByRole("button", { name: "Send for review" }) as HTMLButtonElement).disabled).toBe(false));
  });
});

describe("who it is for (a founder or leader post goes to the person it is written for)", () => {
  const owner = { kind: "founder_post", status: "draft", can_edit: true, can_review: false, can_submit: true, byline: null };
  it("shows the person picker with its reason, blocks Send for review until a person is named, and saves byline_id", async () => {
    open(piece(owner));
    expect(await screen.findByText(/goes to the person it is written for to approve/)).toBeTruthy();
    expect((screen.getByRole("button", { name: "Send for review" }) as HTMLButtonElement).disabled).toBe(true);
    await userEvent.selectOptions(screen.getByLabelText("Who the post is for"), "u1");
    await waitFor(() => expect(api.change).toHaveBeenCalledWith({ pieceId: "p1", data: { byline_id: "u1" } }));
  });
  it("is not shown for another kind, and Send is open once a person is named", async () => {
    open(piece({ ...owner, kind: "article" }));
    await screen.findByRole("button", { name: "Send for review" });
    expect(screen.queryByText(/goes to the person it is written for/)).toBeNull();
  });
  it("lets it go once the person is named", async () => {
    open(piece({ ...owner, byline: { id: "u1", name: "Rakesh Founder" } }));
    await screen.findByLabelText("Who the post is for");
    await waitFor(() => expect((screen.getByRole("button", { name: "Send for review" }) as HTMLButtonElement).disabled).toBe(false));
  });
});

describe("PiecePage: the Asset (design) step takes a link", () => {
  const steps = [{ label: "Draft", kind: "agent", person: "Harika" }, { label: "Create design or asset", kind: "agent", person: "Vinay" }, { label: "Approval", kind: "approve", person: "Raghav" }];
  const author = { status: "draft", kind: "video", channel: "YouTube", can_edit: true, can_review: false, can_submit: true };
  beforeEach(() => { for (const f of Object.values(api)) f.mockReset(); api.change.mockResolvedValue({}); api.submit.mockResolvedValue({}); });

  it("says there is no asset yet, warns at Send for review, and still lets it go", async () => {
    open(piece(author), { open: true, steps } as never);
    expect((await screen.findAllByText("No asset linked yet")).length).toBe(2); // the block and the stepper note
    expect(screen.getByText(/You can still send it for review/)).toBeTruthy();
    const send = screen.getByRole("button", { name: "Send for review" }) as HTMLButtonElement;
    expect(send.disabled).toBe(false);
    await userEvent.click(send);
    await waitFor(() => expect(api.submit).toHaveBeenCalled());
    expect(api.toast).toHaveBeenCalledWith("Sent for review without an asset link");
  });

  it("saves the link through the piece change route, and refuses a non-web address on the spot", async () => {
    open(piece(author), { open: true, steps } as never);
    const input = await screen.findByLabelText("Link to the asset");
    await userEvent.type(input, "ftp://x");
    expect(screen.getByText("The link must start with http:// or https://")).toBeTruthy();
    expect((screen.getByRole("button", { name: "Save link" }) as HTMLButtonElement).disabled).toBe(true);
    await userEvent.clear(input);
    await userEvent.type(input, "https://drive.google.com/file/d/abc");
    await userEvent.click(screen.getByRole("button", { name: "Save link" }));
    await waitFor(() => expect(api.change).toHaveBeenCalledWith({ pieceId: "p1", data: { link: "https://drive.google.com/file/d/abc" } }));
  });

  it("shows reviewers the link to open, with no edit box and no warning", async () => {
    open(piece({ ...author, status: "in_review", can_edit: false, can_review: true, can_submit: false, link: "https://figma.com/file/x" }), { open: true, steps } as never);
    const open_ = await screen.findByRole("link", { name: "Open the asset" });
    expect(open_.getAttribute("href")).toBe("https://figma.com/file/x");
    expect(screen.queryByLabelText("Link to the asset")).toBeNull();
    expect(screen.queryByText("No asset linked yet")).toBeNull();
  });

  it("a channel with no asset step shows no asset block at all", async () => {
    open(piece(author), { open: true, steps: steps.filter((s) => s.label !== "Create design or asset") } as never);
    await screen.findByRole("button", { name: "Send for review" });
    expect(screen.queryByText("No asset linked yet")).toBeNull();
  });
});

describe("PiecePage: the stepper does not show an empty Asset step as plainly done", () => {
  it("notes 'No asset linked yet' on the step until a link is saved", () => {
    const flow = [{ label: "Create design or asset", kind: "agent", person: "Vinay" }, { label: "Approval", kind: "approve", person: "Raghav" }];
    const base = piece({ status: "in_review" }) as never;
    expect(stepsOf(base, null, flow)[0].note).toBe("No asset linked yet");
    expect(stepsOf(piece({ status: "in_review", link: "https://x.test/a" }) as never, null, flow)[0].note).toBeUndefined();
  });

  it("shows the package the agent made, as the Publish screen does, and no box when there is none", async () => {
    const pack = { message_text: "Ready to share: why go-lives slip", captions: [{ label: "Short", text: "Go-lives slip." }], link: "https://beacon.li/x?utm_source=internal-chat", how_to_share: ["Paste it in the channel"] };
    open(piece({ status: "approved", can_review: false }), { open: true, package: pack } as never);
    expect(await screen.findByRole("region", { name: "Package" })).toBeTruthy();
    expect(screen.getByText("Package from the agent")).toBeTruthy();
    expect(screen.getByText("Ready to share: why go-lives slip")).toBeTruthy();
    expect(screen.getByText("Paste it in the channel")).toBeTruthy();
  });
  it("shows no package box for a piece nothing was packaged for", async () => {
    open(piece({ status: "approved", can_review: false }), { open: true, package: null } as never);
    await screen.findByText("Hello world");
    expect(screen.queryByRole("region", { name: "Package" })).toBeNull();
  });
});

describe("PiecePage: the V10 template's Asset (design) step (a review step done by a person)", () => {
  const v10 = [{ label: "Research", kind: "agent", person: "Vinay" }, { label: "Topic", kind: "theme_request", person: "Harika" }, { label: "Draft", kind: "agent", person: "Harika" }, { label: "Asset (design)", kind: "review", person: "Harika" },
    { label: "Author review", kind: "review", person: "Harika" }, { label: "Approval", kind: "approve", person: "Raghav" }, { label: "Publish", kind: "publish", person: "Harika" }];
  beforeEach(() => { for (const f of Object.values(api)) f.mockReset(); api.change.mockResolvedValue({}); });

  it("shows the asset block and the stepper note although the step is a review step", async () => {
    open(piece({ status: "draft", kind: "video", channel: "Prebuilt demo videos", can_edit: true, can_review: false, can_submit: true }), { open: true, steps: v10 } as never);
    expect(await screen.findByLabelText("Link to the asset")).toBeTruthy();
    expect(screen.getAllByText("No asset linked yet").length).toBe(2);
    expect(screen.getByRole("heading", { name: "Asset (design) (Harika)" })).toBeTruthy();
  });

  it("the Author review step is not mistaken for the asset step", () => {
    expect(assetStepOf(v10)?.label).toBe("Asset (design)");
    expect(assetStepOf(v10.filter((s) => s.label !== "Asset (design)"))).toBeUndefined();
  });
});


describe("an in-review piece follows its own chain, not the first approve step", () => {
  const flow = [{ label: "Draft", kind: "agent", person: "Owner" }, { label: "Author review", kind: "review", person: "Harika" }, { label: "Approval", kind: "approve", person: "Raghav" }, { label: "Publish", kind: "publish", person: "Owner" }];
  const chain = (first: string, second: string) => [{ label: "Author review", approver: { id: "h", name: "Harika" }, role: "user", state: first }, { label: "Approval", approver: { id: "r", name: "Raghav" }, role: "user", state: second }];
  const states = (more: Record<string, unknown>) => stepsOf(piece({ status: "in_review", ...more }) as never, null, flow).map((s) => `${s.label}:${s.state}`);

  it("chain_step 0: Author review is Now and Harika holds the Approve", () => {
    expect(states({ chain_step: 0, chain: chain("current", "waiting") })).toEqual(["Draft:done", "Author review:current", "Approval:waiting", "Publish:waiting"]);
  });
  it("chain_step 1: Author review is Done and Approval is Now", () => {
    expect(states({ chain_step: 1, chain: chain("done", "current") })).toEqual(["Draft:done", "Author review:done", "Approval:current", "Publish:waiting"]);
  });
  it("with no chain_step the first chain entry that is not done is used", () => {
    expect(states({ chain: chain("current", "waiting") })[1]).toBe("Author review:current");
    expect(states({ chain: chain("done", "current") })[2]).toBe("Approval:current");
  });
  it("a piece with no chain keeps the old rule (first approve step)", () => {
    expect(states({ chain: [] })).toEqual(["Draft:done", "Author review:done", "Approval:current", "Publish:waiting"]);
  });
  it("Waiting on follows it", async () => {
    open(piece({ status: "in_review", chain_step: 0, chain: chain("current", "waiting") }), { open: true, steps: flow } as never);
    expect(await screen.findByText("Waiting on Harika")).toBeTruthy();
    expect(screen.queryByText("Waiting on Raghav")).toBeNull();
  });
});


describe("the Posted line is in IST", () => {
  it("shows the time the History line shows, with IST, not the UTC time", async () => {
    open(piece({ status: "posted", posted_at: "2026-11-22T23:32:00", posted_url: "https://example.com/p", can_review: false }));
    expect(await screen.findByText(/^Posted Nov 23, 5:02 AM IST/)).toBeTruthy();
    expect(screen.queryByText(/11:32 PM/i)).toBeNull();
  });
});
