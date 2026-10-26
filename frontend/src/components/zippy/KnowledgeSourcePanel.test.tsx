import { render, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { IndexStatus, SelectedDriveFolder } from "../../lib/api";
import { KnowledgeSourcePanel } from "./KnowledgeSourcePanel";

const api = vi.hoisted(() => ({
  status: vi.fn(),
  reindex: vi.fn(),
  reindexAdmin: vi.fn(),
}));
vi.mock("../../lib/api", () => ({ knowledgeApi: api }));

const indexed: IndexStatus = {
  folder_id: "folder-a",
  folder_name: "Sales",
  is_admin_folder: false,
  total_files: 3,
  successful: 3,
  failed: 0,
  total_chunks: 9,
  files: [],
};
const folder = (id: string) => ({ folder_id: id, folder_name: "Sales", is_admin_folder: false }) as SelectedDriveFolder;

function renderPanel(userFolder: SelectedDriveFolder | null) {
  return render(
    <KnowledgeSourcePanel
      isAdmin={false}
      connected
      driveLoading={false}
      userFolder={userFolder}
      adminFolder={null}
      driveMessage={null}
      onOpenPicker={() => {}}
      onClearUser={() => {}}
    />,
  );
}

describe("KnowledgeSourcePanel auto-sync", () => {
  beforeEach(() => {
    api.status.mockReset().mockResolvedValue(indexed);
    api.reindex.mockReset().mockResolvedValue({ ok: true, report: {} });
  });

  it("does not re-scan an indexed folder every time Settings opens", async () => {
    renderPanel(folder("folder-a"));
    await waitFor(() => expect(api.status).toHaveBeenCalled());
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(api.reindex).not.toHaveBeenCalled();
  });

  it("syncs once when the user picks a different folder", async () => {
    const { rerender } = renderPanel(folder("folder-a"));
    await waitFor(() => expect(api.status).toHaveBeenCalled());
    rerender(
      <KnowledgeSourcePanel
        isAdmin={false}
        connected
        driveLoading={false}
        userFolder={folder("folder-b")}
        adminFolder={null}
        driveMessage={null}
        onOpenPicker={() => {}}
        onClearUser={() => {}}
      />,
    );
    await waitFor(() => expect(api.reindex).toHaveBeenCalledTimes(1));
  });

  it("syncs a selected folder the server has never indexed", async () => {
    api.status.mockResolvedValue({ ...indexed, total_files: 0, successful: 0, total_chunks: 0 });
    renderPanel(folder("folder-a"));
    await waitFor(() => expect(api.reindex).toHaveBeenCalledTimes(1));
  });
});

describe("KnowledgeSourcePanel background indexing", () => {
  beforeEach(() => {
    api.status.mockReset();
    api.reindex.mockReset();
  });

  it("follows a queued run until it finishes instead of claiming it is complete", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      const report = {
        folder_id: "folder-b", folder_name: "Sales", scope: "user" as const, files_scanned: 4, files_indexed: 4,
        files_skipped_unchanged: 0, files_skipped_unsupported: 0, files_failed: 0, chunks_written: 12, errors: [],
      };
      api.status
        .mockResolvedValueOnce({ ...indexed, total_files: 0, successful: 0, total_chunks: 0 })
        .mockResolvedValueOnce({ ...indexed, indexing: true })
        .mockResolvedValueOnce({ ...indexed, indexing: true })
        .mockResolvedValue({ ...indexed, indexing: false, last_report: report });
      api.reindex.mockResolvedValue({ ok: true, report: { status: "queued" } });

      const { findByText } = renderPanel(folder("folder-b"));
      expect(await findByText(/Indexing started/)).toBeTruthy();
      // Three 5 s polls: indexing, indexing, done.
      for (let i = 0; i < 3; i += 1) await vi.advanceTimersByTimeAsync(5000);
      expect(await findByText(/indexed 4 \/ 4 files/)).toBeTruthy();
    } finally {
      vi.useRealTimers();
    }
  });
});
