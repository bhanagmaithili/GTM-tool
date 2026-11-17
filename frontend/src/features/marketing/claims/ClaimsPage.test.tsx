import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { ClaimsPage } from "./ClaimsPage";

const api = vi.hoisted(() => ({ list: vi.fn(), create: vi.fn(), approve: vi.fn(), one: vi.fn() }));
vi.mock("./claimsApi", () => ({
  useClaims: (status?: string) => ({ data: api.list(status), isLoading: false, error: null }),
  useClaim: () => ({ data: api.one(), isLoading: false, error: null }),
  useCompetitors: () => ({ data: ["Rival Co"] }),
  useClaimActions: () => ({
    create: { mutateAsync: api.create, isPending: false },
    change: { mutateAsync: vi.fn(), isPending: false },
    approve: { mutateAsync: api.approve, isPending: false },
    retire: { mutateAsync: vi.fn(), isPending: false },
  }),
}));

const row = (over = {}) => ({
  id: "c1", competitor: "Rival Co", claim: "Rival Co charges per seat", source_url: "https://rival.example/pricing", evidence: null, seen_on: "2026-11-17", expires_on: "2027-05-17", external_id: null, status: "approved", recorded_status: "approved",
  usable: true, can_approve: false, approved_by: { id: "u2", name: "Raghav" }, approved_at: "2026-11-17T00:00:00", created_by: null, created_at: "2026-11-17T00:00:00", updated_at: "2026-11-17T00:00:00", ...over,
});

function show() {
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <TooltipProvider>
        <ClaimsPage />
      </TooltipProvider>
    </QueryClientProvider>,
  );
}

describe("Competitor claims", () => {
  beforeEach(() => {
    api.list.mockReset().mockReturnValue([row(), row({ id: "c2", claim: "Rival Co has no SSO", source_url: null, status: "expired", usable: false }), row({ id: "c3", claim: "Rival Co is slow", status: "draft", recorded_status: "draft", usable: false, can_approve: true, approved_by: null })]);
    api.create.mockReset().mockResolvedValue({ id: "c9" });
    api.approve.mockReset().mockResolvedValue({});
    api.one.mockReset().mockReturnValue({ ...row({ id: "c3", status: "draft", recorded_status: "draft", usable: false, can_approve: true, approved_by: null }), events: [{ id: "e1", kind: "created", by: { id: "u1", name: "Harika" }, body: "Rival Co: slow", created_at: "2026-11-17T00:00:00" }] });
  });

  it("lists each claim with its status, end date and whether the source is on file", () => {
    show();
    expect(screen.getByText("Rival Co charges per seat")).toBeInTheDocument();
    expect(screen.getByText("Approved", { selector: "span" })).toBeInTheDocument();
    expect(screen.getByText("Expired")).toBeInTheDocument();
    expect(screen.getByText("Waiting for approval")).toBeInTheDocument();
    expect(screen.getAllByText(/source on file/).length).toBeGreaterThan(0); // two of the three rows have one
    expect(screen.getByText(/no source yet/)).toBeInTheDocument();
  });

  it("asks for the competitor and the wording before saving, then saves a draft", async () => {
    show();
    await userEvent.click(screen.getByRole("button", { name: /Add a claim/ }));
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(screen.getByText("Say which competitor")).toBeInTheDocument();
    expect(api.create).not.toHaveBeenCalled();
    await userEvent.type(screen.getByLabelText("Competitor"), "Rival Co");
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(screen.getByText("Write the claim as it may be printed")).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText(/The claim, as it may be printed/), "Rival Co charges per seat");
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(api.create).toHaveBeenCalledWith({ competitor: "Rival Co", claim: "Rival Co charges per seat" });
  });

  it("shows Approve only when the server says you may, and approves a draft", async () => {
    show();
    await userEvent.click(screen.getByText("Rival Co is slow"));
    await userEvent.click(screen.getByRole("button", { name: "Approve" }));
    expect(api.approve).toHaveBeenCalledWith("c3");
    expect(screen.getByText(/Harika/)).toBeInTheDocument();
  });

  it("hides Approve from someone who may not approve", async () => {
    api.one.mockReturnValue({ ...row({ id: "c3", status: "draft", recorded_status: "draft", usable: false, can_approve: false, approved_by: null }), events: [] });
    show();
    await userEvent.click(screen.getByText("Rival Co is slow"));
    expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
    expect(screen.getByText("The product reviewer or an admin approves it")).toBeInTheDocument();
  });

  it("opens a web source as a link but never makes a javascript: source clickable", async () => {
    api.one.mockReturnValue({ ...row({ id: "c3", status: "draft", recorded_status: "draft", usable: false, can_approve: false, approved_by: null, source_url: "https://rival.example/pricing" }), events: [] });
    const first = show();
    await userEvent.click(screen.getByText("Rival Co is slow"));
    expect(screen.getByRole("link", { name: "Open the source" })).toHaveAttribute("href", "https://rival.example/pricing");
    first.unmount();
    api.one.mockReturnValue({ ...row({ id: "c3", status: "draft", recorded_status: "draft", usable: false, can_approve: false, approved_by: null, source_url: "javascript:alert(1)" }), events: [] });
    show();
    await userEvent.click(screen.getByText("Rival Co is slow"));
    expect(screen.queryByRole("link", { name: "Open the source" })).toBeNull();
    expect(screen.getByText(/isn't a web link/)).toBeInTheDocument();
  });
});
