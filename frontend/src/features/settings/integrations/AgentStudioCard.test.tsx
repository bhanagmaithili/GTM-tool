import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { ConnectionView } from "@/shared/api/generated/model";
import { AgentStudioCard } from "./AgentStudioCard";

const api = vi.hoisted(() => ({ data: null as unknown, generate: vi.fn(), revoke: vi.fn(), save: vi.fn(), test: vi.fn(), draftNow: vi.fn(), setQueryData: vi.fn() }));

vi.mock("@tanstack/react-query", async (load) => ({ ...(await load<object>()), useQueryClient: () => ({ setQueryData: api.setQueryData }) }));
vi.mock("@/shared/api/generated/sourcing/sourcing", () => ({
  useGetStudioConnection: () => ({ data: api.data, isLoading: false, error: null }),
  getGetStudioConnectionQueryKey: () => ["connection"],
  generateStudioToken: api.generate,
  revokeStudioToken: api.revoke,
  saveStudioAgentAccess: api.save,
  testStudioConnection: api.test,
}));

vi.mock("@/shared/api/generated/outreach/outreach", () => ({ draftOutreachNow: api.draftNow }));

const view = (fields: Partial<ConnectionView> = {}): ConnectionView => ({
  token_set: false, token_last4: null, token_created_at: null, token_created_by: null, agent_key_set: false, agent_secret_set: false, agent_user_id: null, results_url: "https://gtm.beacon.li/api/v1/studio/results", ...fields,
}); // prettier-ignore

describe("Settings: Agent Studio", () => {
  beforeEach(() => {
    for (const mock of [api.generate, api.revoke, api.save, api.test, api.draftNow, api.setQueryData]) mock.mockReset();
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

  it("tests the connection, and says how far it got", async () => {
    const waiting = { state: "waiting" as const, message: "Waiting for the agent's answer.", started_at: "2026-11-01T08:00:00Z", ended_at: null };
    api.test.mockResolvedValue(view({ last_test: waiting }));
    render(<AgentStudioCard />);
    expect(screen.getByText("No result has come back from Studio yet.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Test the connection" }));
    await waitFor(() => expect(api.setQueryData).toHaveBeenCalledWith(["connection"], view({ last_test: waiting })));
  });

  it("won't start a second test while one's waiting, and shows a failure in words", () => {
    api.data = view({ last_test: { state: "waiting", message: "Waiting for the agent's answer.", started_at: "2026-11-01T08:00:00Z", ended_at: null } });
    const { unmount } = render(<AgentStudioCard />);
    expect((screen.getByRole("button", { name: "Waiting for the answer" }) as HTMLButtonElement).disabled).toBe(true);
    unmount();
    api.data = view({ last_test: { state: "refused", message: "Studio didn't start the agent.", started_at: "2026-11-01T08:00:00Z", ended_at: "2026-11-01T08:00:01Z" } });
    render(<AgentStudioCard />);
    expect(screen.getByText("Studio didn't start the agent.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Test the connection" })).toBeTruthy();
  });

  it("writes a draft for one contact and says where to find it", async () => {
    api.draftNow.mockResolvedValue({ id: "d1", contact: { name: "Test Person" } });
    render(
      <MemoryRouter>
        <AgentStudioCard />
      </MemoryRouter>,
    );
    const button = screen.getByRole("button", { name: "Draft now" }) as HTMLButtonElement;
    expect(button.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("Contact's email"), { target: { value: " test@beacon.li " } });
    fireEvent.click(button);
    await waitFor(() => expect(api.draftNow).toHaveBeenCalledWith({ email: "test@beacon.li" }));
    expect(await screen.findByText(/Writing a draft for Test Person/)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Open Review & send" }).getAttribute("href")).toBe("/review-send");
  });

  it("says why when a draft can't start, and keeps what was typed", async () => {
    api.draftNow.mockRejectedValue(new Error("Marked do not contact."));
    render(
      <MemoryRouter>
        <AgentStudioCard />
      </MemoryRouter>,
    );
    fireEvent.change(screen.getByLabelText("Contact's email"), { target: { value: "test@beacon.li" } });
    fireEvent.click(screen.getByRole("button", { name: "Draft now" }));
    await waitFor(() => expect(api.draftNow).toHaveBeenCalled());
    expect((screen.getByLabelText("Contact's email") as HTMLInputElement).value).toBe("test@beacon.li");
    expect(screen.queryByText(/Writing a draft/)).toBeNull();
  });
});
