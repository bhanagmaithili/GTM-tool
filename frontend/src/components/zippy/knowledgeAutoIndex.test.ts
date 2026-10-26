import { describe, expect, it } from "vitest";
import type { IndexStatus } from "../../lib/api";
import { shouldAutoIndex } from "./knowledgeAutoIndex";

const status = (files: number): IndexStatus => ({
  folder_id: "folder-a",
  folder_name: "Sales",
  is_admin_folder: false,
  total_files: files,
  successful: files,
  failed: 0,
  total_chunks: files * 4,
  files: [],
});

describe("shouldAutoIndex", () => {
  it("does not re-scan an already indexed folder when Settings opens", () => {
    expect(shouldAutoIndex(undefined, "folder-a", status(12))).toBe(false);
  });

  it("syncs a folder the server has never indexed", () => {
    expect(shouldAutoIndex(undefined, "folder-a", status(0))).toBe(true);
  });

  it("syncs when the user picks a different folder", () => {
    expect(shouldAutoIndex("folder-a", "folder-b", status(12))).toBe(true);
    expect(shouldAutoIndex(null, "folder-b", status(12))).toBe(true);
  });

  it("syncs when the status describes a different folder than the one selected", () => {
    expect(shouldAutoIndex(undefined, "folder-b", status(12))).toBe(true);
  });

  it("does nothing without a folder or for the same folder", () => {
    expect(shouldAutoIndex(undefined, null, status(0))).toBe(false);
    expect(shouldAutoIndex("folder-a", "folder-a", status(0))).toBe(false);
  });
});
