import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { AssetsPanel } from "./AssetsPanel";

const state = vi.hoisted(() => ({
  list: {} as Record<string, unknown>,
  make: vi.fn(),
  create: vi.fn(),
  toast: { success: vi.fn(), error: vi.fn() },
}));
vi.mock("@/shared/api/generated/marketing-assets/marketing-assets", () => ({
  useListMarketingAssets: () => state.list,
  useCreateMarketingAsset: () => ({ mutateAsync: state.create, isPending: false }),
  useMakeTrackedLink: () => ({ mutateAsync: state.make, isPending: false }),
  getListMarketingAssetsQueryKey: () => ["assets"],
}));
vi.mock("./AssetMetrics", () => ({ AssetMetrics: () => null })); // phase 3 strip has its own test
vi.mock("@/shared/ui", async (importOriginal) => ({ ...(await importOriginal<typeof import("@/shared/ui")>()), toast: state.toast }));

const kinds = [
  { value: "post", label: "Post" },
  { value: "newsletter", label: "Newsletter" },
];
const asset = { id: "a1", title: "Q4 launch post", kind: "post" };

function show() {
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <AssetsPanel />
    </QueryClientProvider>,
  );
}

describe("AssetsPanel", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    Object.assign(navigator, { clipboard: { writeText: vi.fn().mockResolvedValue(undefined) } });
  });

  it("shows nothing when the server refuses the role", () => {
    state.list = { isLoading: false, isError: true };
    const { container } = show();
    expect(container).toBeEmptyDOMElement();
  });

  it("lists assets and copies one's tracked link", async () => {
    state.list = { isLoading: false, isError: false, data: { items: [asset], kinds } };
    state.make.mockResolvedValue({ link: "https://beacon.li/q4?utm_source=linkedin", reason: null });
    show();
    expect(screen.getByText("Q4 launch post")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /copy tracked link for q4 launch post/i }));
    await waitFor(() => expect(navigator.clipboard.writeText).toHaveBeenCalledWith("https://beacon.li/q4?utm_source=linkedin"));
    expect(state.make).toHaveBeenCalledWith({ assetId: "a1" });
    expect(state.toast.success).toHaveBeenCalled();
  });

  it("says so when the asset has no address yet, and copies nothing", async () => {
    state.list = { isLoading: false, isError: false, data: { items: [asset], kinds } };
    state.make.mockResolvedValue({ link: null, reason: "Add the asset's address first." });
    show();
    fireEvent.click(screen.getByRole("button", { name: /copy tracked link/i }));
    await waitFor(() => expect(state.toast.error).toHaveBeenCalledWith("Add the asset's address first."));
    expect(navigator.clipboard.writeText).not.toHaveBeenCalled();
  });

  it("adds an asset with the kind chosen from the list", async () => {
    state.list = { isLoading: false, isError: false, data: { items: [], kinds } };
    state.create.mockResolvedValue({});
    show();
    fireEvent.click(screen.getByRole("button", { name: "Add asset" }));
    fireEvent.change(screen.getByLabelText("Title"), { target: { value: "Nov issue" } });
    fireEvent.change(screen.getByLabelText("Kind"), { target: { value: "newsletter" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(state.create).toHaveBeenCalledWith({ data: { title: "Nov issue", kind: "newsletter", url: null } }));
  });
});
