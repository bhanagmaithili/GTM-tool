import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";

import { DefaultAgentsBlock } from "./DefaultAgentsBlock";

const h = vi.hoisted(() => ({ error: false, save: vi.fn(), reset: vi.fn() }));
const roles = (draft: string) => ({ research: "research", draft, checker: "checker", package: "framer-packager" });
vi.mock("@/shared/api/generated/marketing-workflows/marketing-workflows", () => ({
  useAgentDefaultsRead: () => ({ isPending: false, isError: h.error, data: h.error ? undefined : {
    channels: [{ channel: "Blog articles", type_key: "piece", type_label: "Piece", roles: roles("longform"), overridden: true }, { channel: "Newsletter", type_key: "piece", type_label: "Piece", roles: { research: null, draft: "email-drafter", checker: null, package: null }, overridden: false }, { channel: "Community answers", type_key: "community_answer", type_label: "Community answer", roles: roles("community-answer"), overridden: false }],
    agents: [{ value: "stub (test)", label: "Stub", selectable: true }, { value: "longform", label: "Longform", selectable: true }, { value: "research", label: "Research", selectable: true }, { value: "checker", label: "Checker", selectable: true }, { value: "framer-packager", label: "Framer Packager", selectable: false, reason: "Slot not set up" }],
    role_labels: { research: "Research", draft: "Draft", checker: "Checker", package: "Packager" } } }),
  useAgentDefaultsSave: () => ({ mutate: h.save, isPending: false }), useAgentDefaultsReset: () => ({ mutate: h.reset, isPending: false }), getAgentDefaultsReadQueryKey: () => ["ad"],
}));
const wrap = (type: string) => render(<QueryClientProvider client={new QueryClient()}><DefaultAgentsBlock typeKey={type} /></QueryClientProvider>);

describe("Default agents block", () => {
  it("lists the channels of the type with a select per step, saves one channel's change, greys a slot that is not set up and resets to the seed", async () => {
    wrap("piece");
    const block = screen.getByRole("region", { name: "Default agents" });
    expect(within(block).getByText("Blog articles")).toBeTruthy();
    expect(within(block).queryByText("Community answers")).toBeNull(); // only this type's channels
    const draft = within(block).getByLabelText("Blog articles: Draft") as HTMLSelectElement;
    expect(draft.value).toBe("longform");
    expect(within(block).getByLabelText("Blog articles: Packager").querySelector('option[value="framer-packager"]')?.textContent).toContain("Slot not set up");
    expect(Array.from(draft.options).map((o) => o.value)).not.toContain("stub (test)"); // the stub is not a default for Live
    await userEvent.selectOptions(draft, "research");
    await userEvent.click(within(within(block).getByText("Blog articles").parentElement as HTMLElement).getByRole("button", { name: "Save" }));
    expect(h.save.mock.calls[0][0]).toEqual({ channel: "Blog articles", data: { research: "research", draft: "research", checker: "checker", package: "framer-packager" } });
    await userEvent.click(within(block).getByRole("button", { name: "Reset to the seed" }));
    expect(h.reset).toHaveBeenCalled();
  });
  it("shows nothing for someone who may not read it", () => {
    h.error = true;
    wrap("piece");
    h.error = false;
    expect(screen.queryByRole("region", { name: "Default agents" })).toBeNull();
  });
});
