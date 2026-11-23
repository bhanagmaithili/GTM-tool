import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { HandPost } from "./HandPost";

const api = vi.hoisted(() => ({ profiles: vi.fn() }));
vi.mock("@/shared/api/generated/content/content", () => ({ useGetContentLinkedinProfiles: () => ({ data: api.profiles() }), useListPieceFiles: () => ({ data: { files: [{ id: "11111111-2222-3333-4444-555555555555", name: "cover.png" }] } }) }));
const toast = vi.hoisted(() => ({ success: vi.fn(), error: vi.fn() }));
vi.mock("@/shared/ui", async (original) => ({ ...(await original<object>()), toast }));

const base: Record<string, unknown> = { status: "approved", kind: "post", channel: "LinkedIn (founder)", body: "Hello LinkedIn", byline: { id: "u1", name: "Rakesh" } };
const piece = base as never;
const changed = (more: Record<string, unknown>) => ({ ...base, ...more }) as never;
const profiles = { company: "https://www.linkedin.com/company/beacon-li", people: [{ user_id: "u1", name: "Rakesh", url: "https://www.linkedin.com/in/rakesh" }] };

describe("HandPost", () => {
  beforeEach(() => {
    api.profiles.mockReset().mockReturnValue(profiles);
    toast.success.mockReset();
    toast.error.mockReset();
    Object.assign(navigator, { clipboard: { writeText: vi.fn().mockResolvedValue(undefined) } });
    vi.spyOn(window, "open").mockReturnValue(null);
  });

  it("copies the text and opens the profile of the person the post is for", async () => {
    render(<HandPost piece={piece} />);
    fireEvent.click(screen.getByRole("button", { name: "Copy post and open LinkedIn" }));
    await waitFor(() => expect(window.open).toHaveBeenCalledWith("https://www.linkedin.com/in/rakesh", "_blank", "noopener,noreferrer"));
    expect(navigator.clipboard.writeText).toHaveBeenCalledWith("Hello LinkedIn");
    expect(toast.success).toHaveBeenCalled();
  });

  it("opens the company page when the person has no address, and LinkedIn itself when none is saved", async () => {
    render(<HandPost piece={changed({ byline: { id: "u2", name: "Co-founder" } })} />);
    fireEvent.click(screen.getByRole("button", { name: "Copy post and open LinkedIn" }));
    await waitFor(() => expect(window.open).toHaveBeenCalledWith("https://www.linkedin.com/company/beacon-li", "_blank", "noopener,noreferrer"));
  });

  it("is honest when the person has no address but the company has one", () => {
    render(<HandPost piece={changed({ byline: { id: "u2", name: "John" } })} />);
    expect(screen.getByText(/No LinkedIn address is saved for John, so it opens the company page/)).toBeInTheDocument();
  });

  it("says when no address is saved and still opens LinkedIn", async () => {
    api.profiles.mockReturnValue({ company: null, people: [] });
    render(<HandPost piece={piece} />);
    expect(screen.getByText(/No LinkedIn address is saved for Rakesh or the company/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Copy post and open LinkedIn" }));
    await waitFor(() => expect(window.open).toHaveBeenCalledWith("https://www.linkedin.com/", "_blank", "noopener,noreferrer"));
  });

  it("shows for a founder post as well as a company post, and opens the founder's own profile", async () => {
    render(<HandPost piece={changed({ kind: "founder_post", channel: "LinkedIn founder and leader posts" })} />);
    fireEvent.click(screen.getByRole("button", { name: "Copy post and open LinkedIn" }));
    await waitFor(() => expect(window.open).toHaveBeenCalledWith("https://www.linkedin.com/in/rakesh", "_blank", "noopener,noreferrer"));
  });

  it("opens the company page for a founder post with no byline, and the hint says so", async () => {
    render(<HandPost piece={changed({ kind: "founder_post", channel: "LinkedIn founder and leader posts", byline: null })} />);
    expect(screen.getByText(/opens the company page/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Copy post and open LinkedIn" }));
    await waitFor(() => expect(window.open).toHaveBeenCalledWith("https://www.linkedin.com/company/beacon-li", "_blank", "noopener,noreferrer"));
  });

  it("shows nothing for other kinds even on a LinkedIn channel", () => {
    for (const kind of ["comparison_page", "article", "email_template", "other"]) {
      const { container } = render(<HandPost piece={changed({ kind })} />);
      expect(container).toBeEmptyDOMElement();
    }
  });

  it("shows nothing for anything that is not an approved LinkedIn post", () => {
    const { container } = render(<HandPost piece={changed({ channel: "Blog articles" })} />);
    expect(container).toBeEmptyDOMElement();
    const posted = render(<HandPost piece={changed({ status: "posted" })} />);
    expect(posted.container).toBeEmptyDOMElement();
  });
});
