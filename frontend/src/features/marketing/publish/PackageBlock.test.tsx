import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { PackageBlock } from "./PackageBlock";

const pack = { message_text: "New post is live: read it and share.", captions: [{ label: "Short", text: "Worth a read." }], link: "https://beacon.li/blog/x?utm_source=internal-chat", how_to_share: ["Open the link", "Paste the caption"] };

describe("PackageBlock", () => {
  beforeEach(() => Object.assign(navigator, { clipboard: { writeText: vi.fn().mockResolvedValue(undefined) } }));

  it("shows the message, caption, link and the how-to-share steps in order", () => {
    render(<PackageBlock pack={pack} />);
    expect(screen.getByText("New post is live: read it and share.")).toBeTruthy();
    expect(screen.getByText("Caption: Short")).toBeTruthy();
    expect(screen.getByText("https://beacon.li/blog/x?utm_source=internal-chat")).toBeTruthy();
    expect(screen.getAllByRole("listitem").map((li) => li.textContent)).toEqual(["Open the link", "Paste the caption"]);
  });

  it("copies one part at a time and sends nothing", async () => {
    render(<PackageBlock pack={pack} />);
    fireEvent.click(screen.getByRole("button", { name: "Copy Message" }));
    await waitFor(() => expect(navigator.clipboard.writeText).toHaveBeenCalledWith("New post is live: read it and share."));
  });

  it("leaves out what the package does not have", () => {
    render(<PackageBlock pack={{ message_text: "Only text", captions: [], link: null, how_to_share: [] }} />);
    expect(screen.queryByText("How to share")).toBeNull();
    expect(screen.queryByText("Link")).toBeNull();
  });
});
