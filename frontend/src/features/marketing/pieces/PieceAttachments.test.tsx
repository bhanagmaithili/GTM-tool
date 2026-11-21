import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { ContentPieceDetail } from "@/shared/api/generated/model";
import { refusal, sizeWords } from "./attachmentRules";
import { PieceAttachments } from "./PieceAttachments";

const state = vi.hoisted(() => ({
  files: { files: [] as unknown[], max_bytes: 5242880, max_files: 10, can_change: true },
  usage: { files: 3, pieces: 2, bytes: 3 * 1024 * 1024 },
  admin: false,
  add: vi.fn(async () => ({})),
  remove: vi.fn(async () => ({})),
  cover: vi.fn(async () => ({})),
  apiBlob: vi.fn(async () => new Blob(["x"])),
  download: vi.fn(),
  error: vi.fn(),
  usageEnabled: [] as (boolean | undefined)[],
}));

vi.mock("@tanstack/react-query", async (load) => ({ ...(await load<object>()), useQueryClient: () => ({ invalidateQueries: () => Promise.resolve() }) }));
vi.mock("@/shared/api/generated/content/content", () => ({
  getGetContentPieceQueryKey: (id: string) => ["piece", id],
  getListPieceFilesQueryKey: (id: string) => ["files", id],
  useListPieceFiles: () => ({ data: state.files }),
  useGetPieceFilesUsage: (opts: { query: { enabled?: boolean } }) => (state.usageEnabled.push(opts.query.enabled), { data: opts.query.enabled ? state.usage : undefined }),
  useAddPieceFile: () => ({ mutateAsync: state.add, isPending: false }),
  useRemovePieceFile: () => ({ mutateAsync: state.remove }),
  useSetPieceCover: () => ({ mutateAsync: state.cover }),
}));
vi.mock("@/shared/api/http", async (load) => ({ ...(await load<object>()), apiBlob: state.apiBlob }));
vi.mock("@/shared/lib/csv", () => ({ downloadBlob: state.download }));
vi.mock("@/shared/session/me", () => ({ useCan: () => state.admin }));
vi.mock("@/shared/ui", async (load) => ({ ...(await load<object>()), toast: { error: state.error, success: vi.fn() } }));

const piece = (over: Record<string, unknown> = {}) => ({ id: "p1", kind: "article", new_flow: true, ...over }) as unknown as ContentPieceDetail;
const file = (name: string, type: string, size = 100) => new File([new Uint8Array(size)], name, { type });
const item = (id: string, name: string, kind: "image" | "pdf", over: Record<string, unknown> = {}) => ({ id, name, kind, content_type: kind === "pdf" ? "application/pdf" : "image/png", size: 2048, is_cover: false, url: `/api/v2/content-pieces/p1/files/${id}`, uploaded_at: "2026-11-21T09:00:00", ...over });

beforeEach(() => {
  Object.values(state).forEach((v) => typeof v === "function" && "mockClear" in v && (v as ReturnType<typeof vi.fn>).mockClear());
  state.files = { files: [], max_bytes: 5242880, max_files: 10, can_change: true };
  state.admin = false;
  state.usageEnabled = [];
});

describe("what is wrong with a file is said before it is sent", () => {
  it("names the 5 MB limit, the 10 file limit and a wrong type in plain words, and lets the good ones through", () => {
    expect(refusal(file("a.png", "image/png"), 0)).toBeNull();
    expect(refusal(file("big.png", "image/png", 5 * 1024 * 1024 + 1), 0)).toMatch(/over 5 MB/);
    expect(refusal(file("x.svg", "image/svg+xml"), 0)).toMatch(/only a PNG, JPEG or WebP image or a PDF/);
    expect(refusal(file("a.png", "image/png"), 10)).toMatch(/at most 10 files/);
    expect(sizeWords(2048)).toBe("2 KB");
    expect(sizeWords(3 * 1024 * 1024)).toBe("3.0 MB");
  });
});

describe("PieceAttachments", () => {
  it("renders nothing for a piece on an ordinary channel", () => {
    const { container } = render(<PieceAttachments piece={piece({ new_flow: false })} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("lists the files with their kind and size, marks the cover, and says nothing is sent", () => {
    state.files.files = [item("f1", "hero.png", "image", { is_cover: true }), item("f2", "one-pager.pdf", "pdf")];
    render(<PieceAttachments piece={piece()} />);
    expect(screen.getByText("hero.png")).toBeInTheDocument();
    expect(screen.getByText("Cover")).toBeInTheDocument();
    expect(screen.getByText(/PDF, 2 KB/)).toBeInTheDocument();
    expect(screen.getByText(/Nothing sends or posts them/)).toBeInTheDocument();
    expect(screen.queryAllByRole("button", { name: "Use as cover" })).toHaveLength(0); // the only image is the cover; a PDF can't be one
  });

  it("uploads a picked file, refuses a wrong type without calling the server", async () => {
    render(<PieceAttachments piece={piece()} />);
    const input = screen.getByLabelText("Choose files");
    fireEvent.change(input, { target: { files: [file("good.png", "image/png"), file("bad.svg", "image/svg+xml")] } });
    await waitFor(() => expect(state.add).toHaveBeenCalledTimes(1));
    expect(state.add).toHaveBeenCalledWith({ pieceId: "p1", data: { file: expect.any(File) } });
    expect(state.error).toHaveBeenCalledWith(expect.stringMatching(/only a PNG, JPEG or WebP image or a PDF/));
  });

  it("uploads a dropped file", async () => {
    render(<PieceAttachments piece={piece()} />);
    fireEvent.drop(screen.getByRole("group", { name: "Add files" }), { dataTransfer: { files: [file("drop.pdf", "application/pdf")] } });
    await waitFor(() => expect(state.add).toHaveBeenCalledTimes(1));
  });

  it("asks before removing, then removes; and chooses a cover among images", async () => {
    state.files.files = [item("f1", "a.png", "image"), item("f2", "b.pdf", "pdf")];
    render(<PieceAttachments piece={piece()} />);
    fireEvent.click(screen.getByRole("button", { name: "Use as cover" }));
    await waitFor(() => expect(state.cover).toHaveBeenCalledWith({ pieceId: "p1", data: { file_id: "f1" } }));
    fireEvent.click(screen.getAllByRole("button", { name: "Remove" })[1]);
    expect(screen.getByRole("alert")).toHaveTextContent("Remove b.pdf?");
    expect(state.remove).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Yes, remove" }));
    await waitFor(() => expect(state.remove).toHaveBeenCalledWith({ pieceId: "p1", fileId: "f2" }));
  });

  it("downloads through the signed-in route, never a bare address", async () => {
    state.files.files = [item("f1", "a.png", "image")];
    render(<PieceAttachments piece={piece()} />);
    fireEvent.click(screen.getByRole("button", { name: "a.png" }));
    await waitFor(() => expect(state.download).toHaveBeenCalledWith("a.png", expect.any(Blob)));
    expect(state.apiBlob).toHaveBeenCalledWith("/api/v2/content-pieces/p1/files/f1");
  });

  it("shows no add or remove when you may not change the files", () => {
    state.files = { files: [item("f1", "a.png", "image")] as unknown[], max_bytes: 1, max_files: 10, can_change: false };
    render(<PieceAttachments piece={piece()} />);
    expect(screen.queryByRole("group", { name: "Add files" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Remove" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "a.png" })).toBeInTheDocument();
  });

  it("shows the total size to admins only", () => {
    render(<PieceAttachments piece={piece()} />);
    expect(screen.queryByText(/All pieces together hold/)).not.toBeInTheDocument();
    state.admin = true;
    render(<PieceAttachments piece={piece()} />);
    expect(screen.getByText(/All pieces together hold 3 files, 3\.0 MB/)).toBeInTheDocument();
  });
});
