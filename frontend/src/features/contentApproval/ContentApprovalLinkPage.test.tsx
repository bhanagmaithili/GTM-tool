import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import ContentApprovalLinkPage from "./ContentApprovalLinkPage";

const api = vi.hoisted(() => ({ fetch: vi.fn() }));
vi.mock("@/shared/api/http", () => ({ apiFetch: api.fetch }));

const view = { piece_id: "p1", title: "Encore page", kind: "account_page", body: "The text to check.", requested_by: { id: "u1", name: "Harika" }, step: "Step 1 of 2: Account owner", status: "in_review" };

function open(url: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[url]}>
        <ContentApprovalLinkPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("ContentApprovalLinkPage", () => {
  beforeEach(() => {
    api.fetch.mockReset();
    api.fetch.mockImplementation((path: string) => Promise.resolve(path.endsWith("link/view") ? view : { status: "in_review", title: "Encore page" }));
  });

  it("shows the one piece, who asked and which step, and approves with the link's token", async () => {
    open("/content-approval?approve=TOKEN-TOKEN-TOKEN-TOKEN");
    expect(await screen.findByText("Encore page")).toBeInTheDocument();
    expect(screen.getByText("The text to check.")).toBeInTheDocument();
    expect(screen.getByText(/Asked by Harika/)).toBeInTheDocument();
    expect(screen.getByText(/Step 1 of 2: Account owner/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Approve" }));
    expect(await screen.findByText(/Approved\. Thank you/)).toBeInTheDocument();
    const call = api.fetch.mock.calls.find(([path]) => String(path).endsWith("approve-by-link"));
    expect(JSON.parse(call?.[1].body as string)).toEqual({ token: "TOKEN-TOKEN-TOKEN-TOKEN" });
  });

  it("sends it back only with a note", async () => {
    open("/content-approval?approve=TOKEN-TOKEN-TOKEN-TOKEN");
    await screen.findByText("Encore page");
    expect(screen.getByRole("button", { name: "Send back" })).toBeDisabled();
    await userEvent.type(screen.getByRole("textbox"), "Logo is old.");
    await userEvent.click(screen.getByRole("button", { name: "Send back" }));
    expect(await screen.findByText(/Sent back with your note/)).toBeInTheDocument();
    const call = api.fetch.mock.calls.find(([path]) => String(path).endsWith("send-back-by-link"));
    expect(JSON.parse(call?.[1].body as string)).toEqual({ token: "TOKEN-TOKEN-TOKEN-TOKEN", body: "Logo is old." });
  });

  it("says so when a link has no approval in it", () => {
    open("/content-approval");
    expect(screen.getByText("This link has no approval in it")).toBeInTheDocument();
    expect(api.fetch).not.toHaveBeenCalled();
  });

  it("keeps the card inside the page gutter", async () => {
    open("/content-approval?approve=TOKEN-TOKEN-TOKEN-TOKEN");
    const title = await screen.findByText("Encore page");
    expect(title.closest("div.px-4")).not.toBeNull();
  });
});
