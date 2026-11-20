import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ThemeBlock } from "./ThemeBlock";

const api = vi.hoisted(() => ({ start: vi.fn().mockResolvedValue({}), skip: vi.fn().mockResolvedValue({}), view: { current: {} as Record<string, unknown> } }));
vi.mock("@/shared/api/generated/content/content", () => ({
  useGetThemeTask: () => ({ data: api.view.current, refetch: vi.fn().mockResolvedValue({}) }),
  useThemeAndStart: () => ({ mutateAsync: api.start, isPending: false }),
  useSkipPeriod: () => ({ mutateAsync: api.skip, isPending: false }),
}));

const VIEW = {
  applies: true, task_open: true, run_id: "run-1", sequence_name: "Newsletter", channel_name: "Newsletter", program: "A", period_start: "2026-11-16", current_theme: null, can_act: true, has_agent: true, start_blocked: null,
  backlog_path: "/marketing/backlog?channel=Newsletter", ideas: [{ id: "i1", title: "Encore recap", why: null, rank: 1 }, { id: "i2", title: "Q4 roadmap", why: null, rank: 2 }],
};
const show = () =>
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <ThemeBlock taskId="t1" />
      </MemoryRouter>
    </QueryClientProvider>,
  );

describe("Choose the theme block", () => {
  beforeEach(() => {
    api.start.mockClear();
    api.skip.mockClear();
    api.view.current = VIEW;
  });

  it("shows the Up next ideas with rank 1 chosen, Write my own and the backlog link, and focuses the first control", async () => {
    show();
    expect(screen.getByRole("radio", { name: /Up next 1: Encore recap/ })).toBeChecked();
    expect(screen.getByRole("radio", { name: /Up next 2: Q4 roadmap/ })).not.toBeChecked();
    expect(screen.getByRole("radio", { name: "Write my own" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open the Newsletter backlog" })).toHaveAttribute("href", "/marketing/backlog?channel=Newsletter");
    await waitFor(() => expect(screen.getByRole("radio", { name: /Up next 1/ })).toHaveFocus());
  });

  it("draws nothing for a task that is not a theme task, and opening it sends nothing", () => {
    api.view.current = { applies: false };
    const { container } = show();
    expect(container).toBeEmptyDOMElement();
    expect(api.start).not.toHaveBeenCalled();
  });

  it("asks first: the dialog says it is a paid run before any request, and Cancel sends nothing", async () => {
    show();
    await userEvent.click(screen.getByRole("button", { name: "Use this theme and start the draft" }));
    expect(screen.getByText(/This is a paid Studio run/)).toBeInTheDocument();
    expect(api.start).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(api.start).not.toHaveBeenCalled();
  });

  it("sends the chosen idea with confirm_paid only after the confirm", async () => {
    show();
    await userEvent.click(screen.getByRole("radio", { name: /Up next 2/ }));
    await userEvent.click(screen.getByRole("button", { name: "Use this theme and start the draft" }));
    await userEvent.click(screen.getByRole("button", { name: "Yes, start the paid draft" }));
    expect(api.start).toHaveBeenCalledTimes(1);
    expect(api.start).toHaveBeenCalledWith({ runId: "run-1", data: { confirm_paid: true, backlog_item_id: "i2" } });
  });

  it("sends the person's own words, and needs them", async () => {
    show();
    await userEvent.click(screen.getByRole("radio", { name: "Write my own" }));
    expect(screen.getByRole("button", { name: "Use this theme and start the draft" })).toBeDisabled();
    await userEvent.type(screen.getByRole("textbox", { name: "Your theme" }), "My angle");
    await userEvent.click(screen.getByRole("button", { name: "Use this theme and start the draft" }));
    await userEvent.click(screen.getByRole("button", { name: "Yes, start the paid draft" }));
    expect(api.start).toHaveBeenCalledWith({ runId: "run-1", data: { confirm_paid: true, own_theme: "My angle" } });
  });

  it("Skip this period needs a reason", async () => {
    show();
    await userEvent.click(screen.getByRole("button", { name: "Skip this period" }));
    expect(screen.getByRole("button", { name: "Skip it" })).toBeDisabled();
    await userEvent.type(screen.getByRole("textbox", { name: "Why skip this period?" }), "No news");
    await userEvent.click(screen.getByRole("button", { name: "Skip it" }));
    expect(api.skip).toHaveBeenCalledWith({ runId: "run-1", data: { reason: "No news" } });
    expect(api.start).not.toHaveBeenCalled();
  });

  it("explains why the draft cannot start and keeps the button off", () => {
    api.view.current = { ...VIEW, start_blocked: "Agent drafting is switched off, so this Draft step is for a person to write." };
    show();
    expect(screen.getByRole("button", { name: "Use this theme and start the draft" })).toBeDisabled();
    expect(screen.getByText(/switched off/)).toBeInTheDocument();
  });
});
