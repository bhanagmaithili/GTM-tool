import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { TemplatesPage } from "@/shared/api/generated/model";
import { MyTemplates } from "./MyTemplates";

const api = vi.hoisted(() => ({ page: null as unknown as TemplatesPage, save: vi.fn() }));
vi.mock("@tanstack/react-query", async (load) => ({ ...(await load<object>()), useQueryClient: () => ({ setQueryData: vi.fn() }) }));
vi.mock("@/shared/api/generated/sales-library/sales-library", () => ({
  useGetMyTemplates: () => ({ data: api.page, isLoading: false, error: null }),
  getGetMyTemplatesQueryKey: () => ["my-templates"],
  saveMyTemplate: api.save,
}));

const row = (over: Partial<TemplatesPage["templates"][number]> = {}) => ({ kind: "deal.mom", title: "Follow-up or minutes", purpose: "After the meeting.", default_text: "Write the minutes.", text: "", personalized: false, ...over });

describe("Sales Library → My templates", () => {
  beforeEach(() => {
    api.save.mockReset();
    api.save.mockImplementation(async () => api.page);
  });

  it("shows the default, and Personalized can't be switched on with nothing written", () => {
    api.page = { templates: [row()] };
    render(<MyTemplates readOnly={false} />);
    expect(screen.getByText("Default")).toBeTruthy();
    expect(screen.getByText("Write the minutes.")).toBeTruthy();
    expect((screen.getByRole("switch", { name: "Personalized: Follow-up or minutes" }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByText("Write your wording to switch Personalized on.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Save" })).toBeNull();
  });

  it("saves the rep's wording with Personalized on", async () => {
    api.page = { templates: [row()] };
    render(<MyTemplates readOnly={false} />);
    fireEvent.change(screen.getByLabelText("My wording: Follow-up or minutes"), { target: { value: "Three things I heard." } });
    fireEvent.click(screen.getByRole("switch", { name: "Personalized: Follow-up or minutes" }));
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(api.save).toHaveBeenCalledWith("deal.mom", { text: "Three things I heard.", personalized: true }));
  });

  it("keeps the wording when Personalized is switched off", async () => {
    api.page = { templates: [row({ text: "Three things I heard.", personalized: true })] };
    render(<MyTemplates readOnly={false} />);
    expect(screen.getByText("Personalized")).toBeTruthy();
    fireEvent.click(screen.getByRole("switch", { name: "Personalized: Follow-up or minutes" }));
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(api.save).toHaveBeenCalledWith("deal.mom", { text: "Three things I heard.", personalized: false }));
  });

  it("is read-only while viewing as someone else", () => {
    api.page = { templates: [row({ text: "Mine.", personalized: true })] };
    render(<MyTemplates readOnly />);
    expect((screen.getByLabelText("My wording: Follow-up or minutes") as HTMLTextAreaElement).disabled).toBe(true);
    expect((screen.getByRole("switch", { name: "Personalized: Follow-up or minutes" }) as HTMLButtonElement).disabled).toBe(true);
  });
});
