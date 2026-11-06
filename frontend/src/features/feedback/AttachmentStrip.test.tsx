import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { FeedbackAttachment } from "@/shared/api/generated/model";
import { AttachmentStrip } from "./AttachmentStrip";

const api = vi.hoisted(() => ({ blob: vi.fn(async (_url: string) => new Blob(["bytes"])) }));
vi.mock("@/shared/api/generated/feedback/feedback", () => ({
  getGetFeedbackAttachmentUrl: (id: string, file: string) => `/api/v2/feedback/${id}/attachments/${file}`,
}));
vi.mock("@/shared/api/http", async (original) => ({ ...(await original<object>()), apiBlob: api.blob }));

const file = (id: string, kind: "image" | "video", name: string): FeedbackAttachment => ({ id, kind, filename: name, content_type: kind === "image" ? "image/png" : "video/mp4", size_bytes: 2048 });

describe("AttachmentStrip", () => {
  beforeEach(() => {
    api.blob.mockClear();
    URL.createObjectURL = vi.fn(() => "blob:file");
    URL.revokeObjectURL = vi.fn();
  });

  it("shows nothing for an item with nothing attached", () => {
    const { container } = render(<AttachmentStrip feedbackId="f9" files={[]} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("shows a paperclip with the count, and fetches nothing until it's opened", async () => {
    render(<AttachmentStrip feedbackId="f9" files={[file("a1", "image", "filter.png"), file("a2", "video", "walkthrough.mp4")]} />);
    expect(api.blob).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: /2 attachments/ }));
    expect(await screen.findByRole("dialog")).toHaveTextContent("filter.png");
    await waitFor(() => expect(api.blob).toHaveBeenCalledWith("/api/v2/feedback/f9/attachments/a1"));
    expect(await screen.findByRole("img", { name: "filter.png" })).toHaveAttribute("src", "blob:file");
    await userEvent.click(screen.getByRole("button", { name: "Next" }));
    expect(await screen.findByLabelText("walkthrough.mp4", { selector: "video" })).toHaveAttribute("src", "blob:file");  // the browser's own player
    expect(screen.getByRole("link", { name: /Download/ })).toHaveAttribute("download", "walkthrough.mp4");
  });
});
