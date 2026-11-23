import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { CrmImages } from "./CrmImages";
import { ImageMarkdown } from "./ImageMarkdown";

const api = vi.hoisted(() => ({ blob: vi.fn(), list: vi.fn() }));
vi.mock("@/shared/api/http", async (original) => ({ ...(await original<object>()), apiBlob: api.blob }));
vi.mock("@/shared/api/generated/content/content", async (original) => ({ ...(await original<object>()), listPieceFiles: api.list }));

const ID = "11111111-2222-3333-4444-555555555555";
const show = (text: string) => render(<QueryClientProvider client={new QueryClient()}><CrmImages pieceId="p1"><ImageMarkdown text={text} /></CrmImages></QueryClientProvider>);
beforeEach(() => {
  api.blob.mockReset().mockResolvedValue(new Blob(["x"], { type: "image/png" }));
  api.list.mockReset().mockResolvedValue({ files: [{ id: ID, name: "cover.png", kind: "image", url: `/api/v2/content-pieces/p1/files/${ID}` }, { id: "99999999-2222-3333-4444-555555555555", name: "brief.pdf", kind: "pdf", url: "/pdf" }] });
  URL.createObjectURL = vi.fn(() => "blob:crm-image");
});

describe("images in a draft being read", () => {
  it("a crm-file image is fetched with the session and shown from a blob (no public address)", async () => {
    show(`Before\n\n![Cover](crm-file:${ID})\n\nAfter`);
    expect(screen.getByLabelText("Loading image")).toBeTruthy();
    const img = (await screen.findByAltText("Cover")) as HTMLImageElement;
    expect(img.getAttribute("src")).toBe("blob:crm-image");
    expect(api.blob).toHaveBeenCalledWith(`/api/v2/content-pieces/p1/files/${ID}`);
    expect(screen.getByText("Before")).toBeTruthy();
    expect(screen.getByText("After")).toBeTruthy();
  });
  it("a file that is not this piece's, or is not an image, or is gone, shows a plain 'Image not found' box", async () => {
    show("![Gone](crm-file:00000000-0000-0000-0000-000000000000)\n\n![Doc](crm-file:99999999-2222-3333-4444-555555555555)");
    expect(await screen.findByText("Image not found: Gone")).toBeTruthy();
    expect(await screen.findByText("Image not found: Doc")).toBeTruthy();
    expect(api.blob).not.toHaveBeenCalled();
  });
  it("a download that fails shows the same box, not an error page", async () => {
    api.blob.mockRejectedValue(new Error("boom"));
    show(`![Cover](crm-file:${ID})`);
    expect(await screen.findByText("Image not found: Cover")).toBeTruthy();
  });
  it("an https image shows from its address; any other scheme is never put in an image tag", async () => {
    show("![Web](https://example.com/a.png)\n\n![Bad](javascript:alert(1))\n\n![Plain](http://example.com/b.png)");
    expect(((await screen.findByAltText("Web")) as HTMLImageElement).getAttribute("src")).toBe("https://example.com/a.png");
    await waitFor(() => expect(screen.getAllByText(/Image not found/).length).toBe(2));
    expect(document.querySelector('img[src^="javascript"], img[src^="http:"]')).toBeNull();
  });
  it("text without images renders as before", () => {
    show("Just **words**.");
    expect(screen.getByText("words")).toBeTruthy();
  });
});
