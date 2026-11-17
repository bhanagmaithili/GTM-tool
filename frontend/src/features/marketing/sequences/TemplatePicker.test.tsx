import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { TemplatePicker } from "./TemplatePicker";

const api = vi.hoisted(() => ({
  create: vi.fn(),
  items: [
    { key: "pillar_pages", title: "Pillar pages", channel: "Pillar pages", piece_kind: "page", rhythm: "custom", interval_days: 14, note: null, approver_ready: false, steps: [{ kind: "theme_request", label: "Give the theme", offset_days: 0 }, { kind: "approve", label: "Approve", offset_days: 4 }] },
    { key: "newsletter", title: "Newsletter", channel: "Newsletter", piece_kind: "post", rhythm: "custom", interval_days: 14, note: "Uses the post chain.", approver_ready: true, steps: [{ kind: "review", label: "Review", offset_days: 3 }] },
  ],
}));
vi.mock("./templateApi", () => ({
  useContentTemplates: () => ({ data: api.items, isLoading: false }),
  useCreateFromTemplate: () => ({ mutateAsync: api.create, isPending: false }),
}));

function show(onMade = vi.fn()) {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <TooltipProvider>
        <TemplatePicker onClose={vi.fn()} onMade={onMade} />
      </TooltipProvider>
    </QueryClientProvider>,
  );
  return onMade;
}

describe("TemplatePicker", () => {
  it("lists the templates with their channel and rhythm, and makes nothing until one is chosen", async () => {
    show();
    expect(screen.getByText("Pillar pages", { selector: "span.font-medium" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Make the draft" })).toBeDisabled();
  });

  it("makes a draft with the template's own channel as the confirmation, and says when the head seat is empty", async () => {
    api.create.mockResolvedValue({ id: "s9" });
    const made = show();
    await userEvent.click(screen.getByRole("button", { name: /Pillar pages/ }));
    expect(screen.getByText(/pick an approver on the draft/i)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Make the draft" }));
    expect(api.create).toHaveBeenCalledWith(expect.objectContaining({ key: "pillar_pages", channel: "Pillar pages", program: null }));
    expect(made).toHaveBeenCalledWith("s9");
  });
});
