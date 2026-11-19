import { fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { FiresideTab } from "./FiresideTab";

const api = vi.hoisted(() => ({ champions: {} as Record<string, unknown>, signups: {} as Record<string, unknown>, can: new Set<string>(), save: vi.fn() }));
vi.mock("@/shared/api/generated/events/events", () => ({
  useFiresideChampions: () => ({ data: api.champions, isLoading: false, isError: false }),
  useFiresideSignups: () => ({ data: api.signups, isLoading: false, isError: false }),
  useSetSignupForm: () => ({ mutate: api.save, isPending: false }),
  getFiresideSignupsQueryKey: (id: string) => ["fireside-signups", id],
}));
vi.mock("@/shared/session/me", () => ({ useCan: (c: string) => api.can.has(c) }));

const wrap = () => render(<QueryClientProvider client={new QueryClient()}><FiresideTab eventId="e1" /></QueryClientProvider>);
const account = (over: object = {}) => ({ account_id: "a1", account: "Acme", why: ["Reference permission granted"], permission_expires_on: "2027-03-01", champions: [], ...over });

describe("Fireside tab", () => {
  beforeEach(() => {
    api.can = new Set(["marketing_workspace"]);
    api.save = vi.fn();
    api.champions = { event_id: "e1", accounts: [], note: "Nothing is sent from here." };
    api.signups = { event_id: "e1", form_key: null, signups: [] };
  });

  it("says plainly when nothing is marked or signed up", () => {
    wrap();
    expect(screen.getByTestId("fireside-no-champions")).toHaveTextContent("No champions marked yet");
    expect(screen.getByTestId("fireside-no-signups")).toBeInTheDocument();
    expect(screen.getByText(/Nothing is sent from here/)).toBeInTheDocument();
  });

  it("splits the list into customers who allowed it and Tier 1 accounts, with champions named", () => {
    api.champions = { event_id: "e1", note: "n", accounts: [
      account({ champions: [{ contact_id: "c1", name: "Dana Lee", title: "VP Ops" }] }),
      account({ account_id: "a2", account: "Bigco", why: ["Tier 1"] }),
    ] };
    wrap();
    expect(screen.getByTestId("fireside-permitted")).toHaveTextContent("Acme");
    expect(screen.getByTestId("fireside-permitted")).toHaveTextContent("Dana Lee, VP Ops");
    expect(screen.getByTestId("fireside-tier1")).toHaveTextContent("Bigco");
    expect(screen.getByTestId("fireside-tier1")).toHaveTextContent("No champion marked yet");
    expect(screen.queryByTestId("fireside-no-champions")).toBeNull();
  });

  it("lists sign-ups with fixed dates", () => {
    api.signups = { event_id: "e1", form_key: "fireside-nov", signups: [{ id: "s1", name: "Sam", company: "Initech", title: "CTO", email: "sam@initech.com", created_at: "2026-11-10T09:00:00Z" }] };
    wrap();
    expect(screen.getByTestId("fireside-signup")).toHaveTextContent("Sam");
    expect(screen.getByTestId("fireside-signup")).toHaveTextContent("2026-11-10");
  });

  it("lets only event editors pick the form", () => {
    wrap();
    expect(screen.queryByTestId("fireside-form-picker")).toBeNull();
    expect(screen.getByText("No sign-up form chosen yet.")).toBeInTheDocument();
  });

  it("saves the chosen form key, and clears it when empty", () => {
    api.can = new Set(["manage_events"]);
    wrap();
    fireEvent.change(screen.getByPlaceholderText("From Settings, Website forms"), { target: { value: " fireside-nov " } });
    fireEvent.click(screen.getByText("Save form"));
    expect(api.save).toHaveBeenCalledWith({ eventId: "e1", data: { form_key: "fireside-nov" } });
    fireEvent.change(screen.getByPlaceholderText("From Settings, Website forms"), { target: { value: " " } });
    fireEvent.click(screen.getByText("Save form"));
    expect(api.save).toHaveBeenLastCalledWith({ eventId: "e1", data: { form_key: null } });
  });
});
