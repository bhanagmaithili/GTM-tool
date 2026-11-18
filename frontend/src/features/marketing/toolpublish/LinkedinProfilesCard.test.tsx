import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { LinkedinProfilesCard } from "./LinkedinProfilesCard";

const api = vi.hoisted(() => ({ me: vi.fn(), change: vi.fn() }));
vi.mock("@/shared/api/generated/content/content", () => ({
  getGetContentLinkedinProfilesQueryKey: () => ["li"],
  useGetContentLinkedinProfiles: () => ({ data: { company: "https://www.linkedin.com/company/beacon-li", people: [{ user_id: "u1", name: "Rakesh", url: "https://www.linkedin.com/in/rakesh" }] } }),
  useChangeContentLinkedinProfiles: () => ({ mutateAsync: api.change, isPending: false }),
}));
vi.mock("@/shared/api/generated/team/team", () => ({ useListTeamMembers: () => ({ data: [{ id: "u1", name: "Rakesh" }, { id: "u2", name: "Co-founder" }] }) }));
vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: api.me() }) }));
const show = () => render(<QueryClientProvider client={new QueryClient()}><LinkedinProfilesCard /></QueryClientProvider>);

describe("LinkedinProfilesCard", () => {
  beforeEach(() => {
    api.me.mockReset();
    api.change.mockReset().mockResolvedValue({});
  });

  it("an admin adds a person and saves the whole list", async () => {
    api.me.mockReturnValue({ is_admin: true });
    show();
    fireEvent.click(screen.getByRole("button", { name: "Add a person" }));
    fireEvent.change(screen.getByLabelText("Person 2"), { target: { value: "u2" } });
    fireEvent.change(screen.getByLabelText("Profile address 2"), { target: { value: "https://www.linkedin.com/in/cofounder" } });
    fireEvent.click(screen.getByRole("button", { name: "Save addresses" }));
    await waitFor(() => expect(api.change).toHaveBeenCalledWith({ data: { company: "https://www.linkedin.com/company/beacon-li", people: [{ user_id: "u1", url: "https://www.linkedin.com/in/rakesh" }, { user_id: "u2", url: "https://www.linkedin.com/in/cofounder" }] } }));
  });

  it("everyone else only reads them", () => {
    api.me.mockReturnValue({ is_admin: false });
    show();
    expect(screen.getByText(/Rakesh: https:\/\/www.linkedin.com\/in\/rakesh/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Save addresses" })).not.toBeInTheDocument();
  });
});
