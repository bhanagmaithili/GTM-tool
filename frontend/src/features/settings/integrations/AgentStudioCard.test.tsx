import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { ConnectionView } from "@/shared/api/generated/model";
import { AgentStudioCard } from "./AgentStudioCard";

const api = vi.hoisted(() => ({ data: null as unknown, generate: vi.fn(), revoke: vi.fn(), save: vi.fn(), setQueryData: vi.fn() }));

vi.mock("@tanstack/react-query", async (load) => ({ ...(await load<object>()), useQueryClient: () => ({ setQueryData: api.setQueryData }) }));
vi.mock("@/shared/api/generated/sourcing/sourcing", () => ({
  useGetStudioConnection: () => ({ data: api.data, isLoading: false, error: null }),
  getGetStudioConnectionQueryKey: () => ["connection"],
  generateStudioToken: api.generate,
  revokeStudioToken: api.revoke,
  saveStudioAgentAccess: api.save,
}));

const view = (fields: Partial<ConnectionView> = {}): ConnectionView => ({
  token_set: false, token_last4: null, token_created_at: null, token_created_by: null, agent_key_set: false, agent_secret_set: false, agent_user_id: null, results_url: "https://gtm.beacon.li/api/v1/studio/results", ...fields,
}); // prettier-ignore

describe("Settings: Agent Studio", () => {
  beforeEach(() => {
    for (const mock of [api.generate, api.revoke, api.save, api.setQueryData]) mock.mockReset();
    api.data = view();
  });

  it("shows a new token once", async () => {
    api.generate.mockResolvedValue({ token: "bstudio_secret", connection: view({ token_set: true, token_last4: "cret" }) });
    render(<AgentStudioCard />);
    fireEvent.click(screen.getByRole("button", { name: /Generate service token/ }));
    await waitFor(() => expect(screen.getByText("bstudio_secret")).toBeTruthy());
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Done" }));
    await waitFor(() => expect(screen.queryByText("bstudio_secret")).toBeNull());
  });

  it("asks before replacing or revoking a token", async () => {
    api.data = view({ token_set: true, token_last4: "abcd" });
    api.revoke.mockResolvedValue(view());
    render(<AgentStudioCard />);
    expect(screen.getByText(/Ends abcd/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Revoke" }));
    expect(api.revoke).not.toHaveBeenCalled();
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Revoke" }));
    await waitFor(() => expect(api.revoke).toHaveBeenCalled());
  });

  it("sends only what was typed, and never shows a saved key", async () => {
    api.data = view({ agent_key_set: true, agent_secret_set: true, agent_user_id: "u1" });
    api.save.mockResolvedValue(view({ agent_key_set: true, agent_secret_set: true, agent_user_id: "u1" }));
    render(<AgentStudioCard />);
    const key = screen.getByLabelText("runAgent API key") as HTMLInputElement;
    expect(key.type).toBe("password");
    expect(key.value).toBe("");
    fireEvent.change(key, { target: { value: " new-key " } });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    await waitFor(() => expect(api.save).toHaveBeenCalledWith({ api_key: "new-key" }));
  });
});
