import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { LinkedInNudge } from "./LinkedInNudge";

const state = vi.hoisted(() => ({ data: undefined as unknown }));

vi.mock("@/shared/api/generated/linkedin-send/linkedin-send", () => ({ useGetMyLinkedinSend: () => ({ data: state.data, isFetching: false, refetch: vi.fn() }) }));

describe("My day's LinkedIn notice", () => {
  beforeEach(() => {
    state.data = undefined;
  });

  it("says to update Watchtower, with the download, ahead of anything else", () => {
    state.data = { update_required: true, min_version: "0.3.3", version: "0.3.0", download_url: "https://drive.google.com/uc?export=download&id=file1", open_linkedin: true, approved: 4 };
    render(<LinkedInNudge />);
    expect(screen.getByRole("status")).toHaveTextContent("Update Watchtower to 0.3.3");
    expect(screen.getByRole("link", { name: /Download Watchtower/ })).toHaveAttribute("href", "https://drive.google.com/uc?export=download&id=file1");
    expect(screen.queryByText(/Open LinkedIn to send/)).not.toBeInTheDocument();
  });

  it("says who to ask when no link is set", () => {
    state.data = { update_required: true, min_version: "0.3.3", version: "0.3.0", download_url: null, open_linkedin: false, approved: 0 };
    render(<LinkedInNudge />);
    expect(screen.getByRole("status")).toHaveTextContent("No download link yet. Ask an admin.");
  });

  it("says a newer Watchtower is out, with Download, while theirs still sends", () => {
    state.data = { update_required: false, update_available: true, latest_version: "0.3.5", version: "0.3.4", whats_new: "Makes the Beacon Watch list.", download_url: "https://drive.google.com/uc?export=download&id=file1", open_linkedin: false, approved: 0 };
    render(<LinkedInNudge />);
    expect(screen.getByRole("status")).toHaveTextContent("Watchtower 0.3.5 is out");
    expect(screen.getByRole("link", { name: /Download/ })).toHaveAttribute("href", "https://drive.google.com/uc?export=download&id=file1");
  });

  it("says nothing when it's current and nothing's waiting", () => {
    state.data = { update_required: false, open_linkedin: false, approved: 0 };
    const { container } = render(<LinkedInNudge />);
    expect(container).toBeEmptyDOMElement();
  });
});
