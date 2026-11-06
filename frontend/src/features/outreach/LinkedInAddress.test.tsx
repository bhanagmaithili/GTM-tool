import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { DraftCard } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { LinkedInAddress, searchLine } from "./LinkedInAddress";
import { OpenLink } from "./OpenLink";

const api = vi.hoisted(() => ({ save: vi.fn() }));
vi.mock("@/shared/api/generated/outreach/outreach", () => ({ outreachDraftLinkedinAddress: api.save, outreachDraftLinkedinOpened: vi.fn() }));
vi.mock("@/shared/api/http", async (load) => ({ ...(await load<object>()), isApiError: (error: unknown) => Boolean((error as { isApi?: boolean })?.isApi) }));

const card = (contact: object = {}): DraftCard =>
  ({ id: "d1", channel: "linkedin_connect", channel_label: "LinkedIn connect", contact: { id: "c1", name: "Dana Smith", title: "VP Operations", linkedin_url: null, ...contact }, account: { id: "a1", name: "Acme Corp" } }) as unknown as DraftCard;

function show(found: DraftCard, onSaved = vi.fn()) {
  render(
    <MemoryRouter>
      <TooltipProvider>
        <LinkedInAddress card={found} onSaved={onSaved} />
      </TooltipProvider>
    </MemoryRouter>,
  );
  return onSaved;
}

describe("LinkedIn address on a card", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    Object.assign(navigator, { clipboard: { writeText: vi.fn().mockResolvedValue(undefined) } });
  });

  it("searches the name, company and title together", () => {
    expect(searchLine(card())).toBe("Dana Smith Acme Corp VP Operations");
    expect(searchLine({ ...card({ title: null }), account: null } as unknown as DraftCard)).toBe("Dana Smith");
  });

  it("copies who to look for and opens Google, and Open link waits", () => {
    const opener = vi.spyOn(window, "open").mockReturnValue(null);
    show(card());

    fireEvent.click(screen.getByRole("button", { name: /Search web/ }));

    expect(opener).toHaveBeenCalledWith("https://www.google.com/", "_blank", "noopener,noreferrer");
    expect(navigator.clipboard.writeText).toHaveBeenCalledWith("Dana Smith Acme Corp VP Operations");
    expect(screen.getByRole("button", { name: /Open link/ })).toBeDisabled();
  });

  it("saves the address they paste, and says so", async () => {
    api.save.mockResolvedValue(undefined);
    const onSaved = show(card());
    expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();

    fireEvent.change(screen.getByLabelText("LinkedIn address"), { target: { value: "linkedin.com/in/dana-smith" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => expect(api.save).toHaveBeenCalledWith("d1", { linkedin_url: "linkedin.com/in/dana-smith" }));
    await waitFor(() => expect(onSaved).toHaveBeenCalled());
  });

  it("shows why an address was refused, on the card", async () => {
    api.save.mockRejectedValue(Object.assign(new Error("That's a Sales Navigator address. Open their profile on LinkedIn and paste the address from the browser."), { isApi: true }));
    show(card());

    fireEvent.change(screen.getByLabelText("LinkedIn address"), { target: { value: "linkedin.com/sales/lead/x" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("That's a Sales Navigator address.");
  });

  it("is what Open link becomes for someone with no LinkedIn address, and not for someone who has one", () => {
    const { rerender } = render(
      <MemoryRouter>
        <TooltipProvider>
          <OpenLink card={card()} words="Hi" />
        </TooltipProvider>
      </MemoryRouter>,
    );
    expect(screen.getByRole("button", { name: /Search web/ })).toBeInTheDocument();
    rerender(
      <MemoryRouter>
        <TooltipProvider>
          <OpenLink card={card({ linkedin_url: "https://www.linkedin.com/in/dana-smith/" })} words="Hi" />
        </TooltipProvider>
      </MemoryRouter>,
    );
    expect(screen.queryByRole("button", { name: /Search web/ })).toBeNull();
    expect(screen.getByRole("button", { name: /Open link/ })).toBeEnabled();
  });
});
