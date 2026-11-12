import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { DraftCard } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { OpenLink } from "../OpenLink";

const api = vi.hoisted(() => ({ opened: vi.fn(), make: vi.fn(), toast: vi.fn() }));
vi.mock("@/shared/api/generated/outreach/outreach", () => ({ outreachDraftLinkedinOpened: api.opened }));
vi.mock("@/shared/api/generated/linkedin-send/linkedin-send", () => ({ makeLinkedinExpectation: api.make }));
vi.mock("@/shared/ui", async (load) => ({ ...(await load<object>()), toast: Object.assign(vi.fn(), { success: api.toast, error: vi.fn(), message: vi.fn() }) }));

const card = { id: "d1", channel: "linkedin_connect", channel_label: "LinkedIn connect", contact: { id: "c1", name: "Dana Lee", linkedin_url: "https://www.linkedin.com/in/dana" } } as unknown as DraftCard;

describe("Open link with the loop", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.spyOn(window, "open").mockReturnValue({ opener: null } as unknown as Window);
    api.opened.mockResolvedValue({});
    document.documentElement.setAttribute("data-beacon-extension", "watchtower/0.4.9");
    document.documentElement.setAttribute("data-beacon-loop", "1");
  });

  it("opens their LinkedIn and tells the CRM it was opened even when the loop fails", async () => {
    api.make.mockRejectedValue(new Error("down"));
    const onOpened = vi.fn();
    render(<MemoryRouter><TooltipProvider><OpenLink card={card} words="Hi" onOpened={onOpened} /></TooltipProvider></MemoryRouter>);
    fireEvent.click(screen.getByRole("button", { name: /Open link/ }));
    await waitFor(() => expect(onOpened).toHaveBeenCalled());
    expect(window.open).toHaveBeenCalledWith("https://www.linkedin.com/in/dana", "_blank");
    expect(api.make).toHaveBeenCalledWith({ draft_id: "d1" });
    document.documentElement.removeAttribute("data-beacon-extension");
    document.documentElement.removeAttribute("data-beacon-loop");
  });
});
