import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { DraftCard } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { LinkedInAddress, searchLine } from "./LinkedInAddress";
import { OpenLink } from "./OpenLink";

const api = vi.hoisted(() => ({ save: vi.fn(), find: vi.fn(), answer: vi.fn() }));
vi.mock("@/shared/api/generated/outreach/outreach", () => ({ outreachDraftLinkedinAddress: api.save, outreachDraftLinkedinOpened: vi.fn(), outreachDraftFindLinkedin: api.find, outreachDraftFindLinkedinAnswer: api.answer }));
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

const found = { state: "found", suggestion_id: "s1", url: "https://www.linkedin.com/in/dana-smith", via: "google", name: "Dana Smith", company: "Acme Corp", message: null };
const LIMIT = "Daily limit reached, paste the address instead.";

describe("Find their LinkedIn", () => {
  beforeEach(() => vi.clearAllMocks());

  it("shows who it searched for and the page to check, which opens in a new tab", async () => {
    api.find.mockResolvedValue(found);
    show(card());
    fireEvent.click(screen.getByRole("button", { name: /Find their LinkedIn/ }));

    const link = await screen.findByRole("link", { name: /linkedin.com\/in\/dana-smith/ });
    expect(api.find).toHaveBeenCalledWith("d1");
    expect(link).toHaveAttribute("target", "_blank");
    expect(link).toHaveAttribute("rel", expect.stringContaining("noopener"));
    expect(screen.getByTestId("address-suggestion")).toHaveTextContent("Dana Smith");
    expect(screen.getByTestId("address-suggestion")).toHaveTextContent("Acme Corp");
    expect(screen.getByRole("button", { name: /Search web/ })).toBeInTheDocument(); // still there as the fallback
  });

  it("Yes saves it and reads the card again", async () => {
    api.find.mockResolvedValue(found);
    api.answer.mockResolvedValue({});
    const onSaved = show(card());
    fireEvent.click(screen.getByRole("button", { name: /Find their LinkedIn/ }));
    fireEvent.click(await screen.findByRole("button", { name: "Yes" }));

    await waitFor(() => expect(api.answer).toHaveBeenCalledWith("d1", "s1", { answer: "yes" }));
    await waitFor(() => expect(onSaved).toHaveBeenCalled());
  });

  it("No takes the suggestion away and leaves the paste box", async () => {
    api.find.mockResolvedValue(found);
    api.answer.mockResolvedValue({});
    const onSaved = show(card());
    fireEvent.click(screen.getByRole("button", { name: /Find their LinkedIn/ }));
    fireEvent.click(await screen.findByRole("button", { name: "No" }));

    await waitFor(() => expect(api.answer).toHaveBeenCalledWith("d1", "s1", { answer: "no" }));
    await waitFor(() => expect(screen.queryByTestId("address-suggestion")).toBeNull());
    expect(onSaved).not.toHaveBeenCalled();
    expect(screen.getByLabelText("LinkedIn address")).toBeInTheDocument();
  });

  it.each([
    ["the daily limit is reached", { state: "limit", name: "Dana Smith", company: "Acme Corp", message: LIMIT }, LIMIT],
    ["nothing sure turns up", { state: "none", name: "Dana Smith", company: "Acme Corp", message: "Nothing sure turned up for them. Paste the address instead." }, "Nothing sure turned up"],
    ["the search isn't available", { state: "unavailable", name: "Dana Smith", company: "Acme Corp", message: "Finding it isn't available right now, paste the address instead." }, "isn't available"],
  ])("says so in plain words when %s, with no card to answer", async (_when, reply, words) => {
    api.find.mockResolvedValue(reply);
    show(card());
    fireEvent.click(screen.getByRole("button", { name: /Find their LinkedIn/ }));

    expect(await screen.findByText(new RegExp(words))).toBeInTheDocument();
    expect(screen.queryByTestId("address-suggestion")).toBeNull();
    expect(screen.getByLabelText("LinkedIn address")).toBeInTheDocument();
  });

  it("reads the card again when they already have an address", async () => {
    api.find.mockResolvedValue({ state: "has_address", name: "Dana Smith", company: "Acme Corp", message: null });
    const onSaved = show(card());
    fireEvent.click(screen.getByRole("button", { name: /Find their LinkedIn/ }));
    await waitFor(() => expect(onSaved).toHaveBeenCalled());
  });

  it("shows why a Yes failed and keeps the suggestion", async () => {
    api.find.mockResolvedValue(found);
    api.answer.mockRejectedValue(Object.assign(new Error("Only whoever sends this step can add it."), { isApi: true }));
    show(card());
    fireEvent.click(screen.getByRole("button", { name: /Find their LinkedIn/ }));
    fireEvent.click(await screen.findByRole("button", { name: "Yes" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Only whoever sends this step");
    expect(screen.getByTestId("address-suggestion")).toBeInTheDocument();
  });
});
