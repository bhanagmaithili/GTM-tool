import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { FactsPage } from "./FactsPage";

const api = vi.hoisted(() => ({ list: vi.fn(), create: vi.fn(), approve: vi.fn(), one: vi.fn(), me: vi.fn() }));
vi.mock("@/shared/api/generated/client-facts/client-facts", () => ({
  useListClientFacts: (params: { status?: string }) => ({ data: api.list(params.status), isLoading: false, error: null }),
  useListFactCustomers: () => ({ data: [{ id: "a1", name: "Encore Co" }] }),
  useCreateClientFact: () => ({ mutateAsync: api.create, isPending: false }),
  useGetClientFact: () => ({ data: api.one(), isLoading: false, error: null }),
  useChangeClientFact: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useApproveClientFact: () => ({ mutateAsync: api.approve, isPending: false }),
  useRetireClientFact: () => ({ mutateAsync: vi.fn(), isPending: false }),
  getGetClientFactQueryKey: (id: string) => ["fact", id],
  getListClientFactsQueryKey: () => ["facts"],
}));

vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: api.me() }) }));

const row = (over = {}) => ({
  id: "f1", account: { id: "a1", name: "Encore Co" }, customer: "Encore Co", named: true, kind: "number", claim: "Cut onboarding from 14 to 6 weeks", value: "6 weeks", source_url: "https://mail.example/t/1", status: "approved", recorded_status: "approved",
  usable: true, approver: null, approved_by: { id: "u2", name: "Raghav" }, approved_at: "2026-11-02T00:00:00", expires_on: null, notes: null, created_by: null, created_at: "2026-11-01T00:00:00", updated_at: "2026-11-01T00:00:00", ...over,
});

function show() {
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <TooltipProvider>
        <FactsPage />
      </TooltipProvider>
    </QueryClientProvider>,
  );
}

describe("Approved facts", () => {
  beforeEach(() => {
    api.list.mockReset().mockReturnValue([row(), row({ id: "f2", claim: "Saved $2M", value: null, source_url: null, status: "draft", recorded_status: "draft", usable: false, approved_by: null })]);
    api.create.mockReset().mockResolvedValue({ id: "f9" });
    api.approve.mockReset().mockResolvedValue({});
    api.me.mockReset().mockReturnValue({ id: "u2", is_admin: false, view_only: false });
    api.one.mockReset().mockReturnValue({ ...row({ id: "f2", status: "draft", recorded_status: "draft", usable: false, approved_by: null }), events: [{ id: "e1", kind: "created", by: { id: "u1", name: "Harika" }, body: "number: Saved $2M", created_at: "2026-11-01T00:00:00" }] });
  });

  it("lists each fact with its figure, its status and whether the source is on file", () => {
    show();
    expect(screen.getAllByText("Encore Co")).toHaveLength(2);
    expect(screen.getByText("Cut onboarding from 14 to 6 weeks")).toBeInTheDocument();
    expect(screen.getByText("Approved", { selector: "span" })).toBeInTheDocument();
    expect(screen.getByText("Waiting for approval")).toBeInTheDocument();
    expect(screen.getByText(/6 weeks · source on file/)).toBeInTheDocument();
    expect(screen.getByText(/No figure yet · no source yet/)).toBeInTheDocument();
  });

  it("asks for the customer and the fact before saving", async () => {
    show();
    await userEvent.click(screen.getByRole("button", { name: /Add a fact/ }));
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(screen.getByText("Pick the customer")).toBeInTheDocument();
    await userEvent.selectOptions(screen.getByLabelText("Customer"), "a1");
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(screen.getByText("Say what the fact is")).toBeInTheDocument();
    expect(api.create).not.toHaveBeenCalled();
  });

  it("lets the customer be typed when it is not in the CRM, and asks for the name", async () => {
    show();
    await userEvent.click(screen.getByRole("button", { name: /Add a fact/ }));
    await userEvent.selectOptions(screen.getByLabelText("Customer"), "__typed__");
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(screen.getByText("Type the customer's name")).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Customer name"), "Keka");
    await userEvent.type(screen.getByLabelText("The fact, in words"), "Cut setup to 4 weeks");
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(api.create).toHaveBeenCalledWith({ data: { customer_name: "Keka", kind: "number", claim: "Cut setup to 4 weeks" } });
  });

  it("marks an anonymised fact in the list and sends the flag when one is added", async () => {
    api.list.mockReturnValue([row({ id: "f3", named: false, claim: "A mid-size HRTech cut setup to 4 weeks" })]);
    show();
    expect(screen.getByText("Anonymised")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /Add a fact/ }));
    await userEvent.selectOptions(screen.getByLabelText("Customer"), "a1");
    await userEvent.selectOptions(screen.getByLabelText("Show the customer's name?"), "anonymised");
    expect(screen.getByText(/can't be approved while the words still name them/)).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("The fact, in words"), "A mid-size HRTech cut setup to 4 weeks");
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(api.create).toHaveBeenCalledWith({ data: { account_id: "a1", kind: "number", named: false, claim: "A mid-size HRTech cut setup to 4 weeks" } });
  });

  it("lets someone approve a waiting fact from its panel", async () => {
    show();
    await userEvent.click(screen.getByText("Saved $2M"));
    await userEvent.click(screen.getByRole("button", { name: "Approve" }));
    expect(api.approve).toHaveBeenCalledWith({ factId: "f2" });
    expect(screen.getByText("added it")).toBeInTheDocument();
  });

  it("keeps the Approve button from the author, who the server would refuse", async () => {
    api.me.mockReturnValue({ id: "u1", is_admin: false, view_only: false });
    api.one.mockReturnValue({ ...row({ id: "f2", status: "draft", recorded_status: "draft", usable: false, approved_by: null, created_by: { id: "u1", name: "Harika" } }), events: [] });
    show();
    await userEvent.click(screen.getByText("Saved $2M"));
    expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
  });

  it("opens a web source as a link but never makes a javascript: source clickable", async () => {
    api.one.mockReturnValue({ ...row({ id: "f2", status: "draft", recorded_status: "draft", usable: false, approved_by: null, source_url: "https://mail.example/t/2" }), events: [] });
    const first = show();
    await userEvent.click(screen.getByText("Saved $2M"));
    expect(screen.getByRole("link", { name: "Open the source" })).toHaveAttribute("href", "https://mail.example/t/2");
    first.unmount();
    api.one.mockReturnValue({ ...row({ id: "f2", status: "draft", recorded_status: "draft", usable: false, approved_by: null, source_url: "javascript:alert(1)" }), events: [] });
    show();
    await userEvent.click(screen.getByText("Saved $2M"));
    expect(screen.queryByRole("link", { name: "Open the source" })).toBeNull();
    expect(screen.getByText(/isn't a web link/)).toBeInTheDocument();
  });
});
