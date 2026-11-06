import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { FeedbackAttachment } from "@/shared/api/generated/model";
import { AttachmentStrip } from "./AttachmentStrip";

const api = vi.hoisted(() => ({ blob: vi.fn(async (_url: string) => new Blob(["bytes"])) }));
vi.mock("@/shared/api/generated/feedback/feedback", () => ({
  getGetFeedbackAttachmentUrl: (id: string, file: string, params?: { preview?: boolean }) => `/api/v2/feedback/${id}/attachments/${file}${params?.preview ? "?preview=true" : ""}`,
}));
vi.mock("@/shared/api/http", async (original) => ({ ...(await original<object>()), apiBlob: api.blob }));

const file = (id: string, kind: "image" | "video", name: string, removed = false): FeedbackAttachment => ({
  id, kind, filename: name, content_type: kind === "image" ? "image/png" : "video/mp4", size_bytes: 2048, has_thumbnail: kind === "image", removed,
});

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

  it("shows a paperclip and up to three thumbnails, +N for the rest, and opens each from the list", async () => {
    render(<AttachmentStrip feedbackId="f9" files={[file("a1", "image", "filter.png"), file("a2", "video", "walkthrough.mp4"), file("a3", "image", "after.png"), file("a4", "image", "extra.png")]} />);
    expect(screen.getByRole("button", { name: /4 attachments/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Open filter.png" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Open walkthrough.mp4" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Open extra.png" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "+1" })).toBeInTheDocument();
    // A thumbnail asks for the small preview, never the file; a video has none.
    await waitFor(() => expect(api.blob).toHaveBeenCalledWith("/api/v2/feedback/f9/attachments/a1?preview=true"));
    expect(api.blob).not.toHaveBeenCalledWith("/api/v2/feedback/f9/attachments/a2?preview=true");

    await userEvent.click(screen.getByRole("button", { name: "Open walkthrough.mp4" }));
    expect(await screen.findByRole("dialog")).toHaveTextContent("walkthrough.mp4");
    await waitFor(() => expect(api.blob).toHaveBeenCalledWith("/api/v2/feedback/f9/attachments/a2"));
    expect(await screen.findByLabelText("walkthrough.mp4", { selector: "video" })).toHaveAttribute("src", "blob:file");
    await userEvent.click(screen.getByRole("button", { name: "Next" }));
    expect(await screen.findByRole("img", { name: "after.png" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Download/ })).toHaveAttribute("download", "after.png");
  });

  it("says a file was deleted after 90 days, without fetching it", async () => {
    render(<AttachmentStrip feedbackId="f9" files={[file("a1", "image", "old.png", true)]} />);
    await userEvent.click(screen.getByRole("button", { name: "Open old.png" }));
    expect(await screen.findByText(/deleted 90 days after the task was finished/)).toBeInTheDocument();
    expect(api.blob).not.toHaveBeenCalled();
  });
});
