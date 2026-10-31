import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { MeRead, PromptsOverview, PromptView } from "@/shared/api/generated/model";
import { PromptsSection } from "./PromptsSection";

const api = vi.hoisted(() => ({ data: null as unknown, save: vi.fn(), reset: vi.fn(), setQueryData: vi.fn() }));

vi.mock("./PromptLibrary", () => ({ PromptLibrary: () => null }));
vi.mock("@tanstack/react-query", async (load) => ({ ...(await load<object>()), useQueryClient: () => ({ setQueryData: api.setQueryData }) }));
vi.mock("@/shared/api/generated/prompts/prompts", () => ({
  useGetPrompts: () => ({ data: api.data, isLoading: false, error: null }),
  getGetPromptsQueryKey: () => ["prompts"],
  savePrompt: api.save,
  resetPrompt: api.reset,
}));

const prompt = (fields: Partial<PromptView> = {}): PromptView => ({
  key: "linkedin_connect", label: "LinkedIn connection note", description: "The short note", instructions: "Under 200 characters", samples: [], default_instructions: "Under 200 characters", edited: false, updated_by: null, updated_at: null, ...fields,
}); // prettier-ignore
const voice = prompt({ key: "voice", label: "Voice and tone", instructions: "Plain words" });
const overview = (fields: Partial<PromptsOverview> = {}, ...prompts: PromptView[]): PromptsOverview => ({ can_edit: true, max_samples: 2, prompts: prompts.length ? prompts : [voice, prompt()], ...fields });
const page = (canEdit = true) => render(<PromptsSection canEdit={canEdit} me={{} as MeRead} />);

describe("Settings: Prompts", () => {
  beforeEach(() => {
    api.save.mockReset();
    api.reset.mockReset();
    api.setQueryData.mockReset();
    api.data = overview();
  });

  it("saves a prompt's instructions and samples together", async () => {
    api.save.mockResolvedValue(overview({}, voice, prompt({ instructions: "Sound human", samples: ["Hi Dana"], edited: true })));
    page();
    fireEvent.change(screen.getByLabelText("LinkedIn connection note instructions"), { target: { value: "Sound human" } });
    fireEvent.click(screen.getByRole("button", { name: /Add a sample/ }));
    fireEvent.change(screen.getByLabelText("LinkedIn connection note sample 1"), { target: { value: "Hi Dana" } });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    await waitFor(() => expect(api.save).toHaveBeenCalledWith("linkedin_connect", { instructions: "Sound human", samples: ["Hi Dana"] }));
    await waitFor(() => expect(api.setQueryData).toHaveBeenCalled());
    expect(screen.queryByRole("button", { name: "Save changes" })).toBeNull();
  });

  it("won't save a prompt with no instructions", () => {
    page();
    fireEvent.change(screen.getByLabelText("LinkedIn connection note instructions"), { target: { value: "  " } });
    expect((screen.getByRole("button", { name: "Save changes" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("removes a sample, and stops offering more at the limit", () => {
    api.data = overview({}, prompt({ samples: ["One", "Two"], edited: true }));
    page();
    expect(screen.queryByRole("button", { name: /Add a sample/ })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Remove sample 1" }));
    expect((screen.getByLabelText("LinkedIn connection note sample 1") as HTMLTextAreaElement).value).toBe("Two");
    expect(screen.getByRole("button", { name: /Add a sample/ })).toBeTruthy();
  });

  it("offers a reset only once it's been changed, and asks first", async () => {
    api.reset.mockResolvedValue(overview());
    api.data = overview({}, voice, prompt({ instructions: "Mine", edited: true, updated_at: "2026-10-30T10:00:00Z", updated_by: { id: "u1", name: "Rakesh Vaddadi" } }));
    page();
    expect(screen.getAllByRole("button", { name: "Reset to default" })).toHaveLength(1);
    expect(screen.getByText(/Last changed by Rakesh Vaddadi/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Reset to default" }));
    expect(api.reset).not.toHaveBeenCalled();
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Reset" }));
    await waitFor(() => expect(api.reset).toHaveBeenCalledWith("linkedin_connect"));
  });

  it("voice and tone has no samples of its own", () => {
    page();
    expect(screen.queryByLabelText("Voice and tone sample 1")).toBeNull();
    expect(screen.getAllByRole("button", { name: /Add a sample/ })).toHaveLength(1);
  });

  it("reads only for someone who can't change it", () => {
    api.data = overview({ can_edit: false });
    page(false);
    expect((screen.getByLabelText("LinkedIn connection note instructions") as HTMLTextAreaElement).disabled).toBe(true);
    expect(screen.queryByRole("button", { name: /Add a sample/ })).toBeNull();
    expect(screen.getByText(/Only someone who manages sequences/)).toBeTruthy();
  });
});
