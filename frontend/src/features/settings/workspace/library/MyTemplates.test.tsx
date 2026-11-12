import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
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

const row = (over: Partial<TemplatesPage["templates"][number]> = {}) => ({ kind: "deal.mom", group: "After a meeting", title: "Follow-up or minutes", purpose: "After the meeting.", default_text: "Write the minutes.", text: "", personalized: false, ...over });

const show = (readOnly = false, at = "/settings/sales-library") =>
  render(
    <MemoryRouter initialEntries={[at]}>
      <MyTemplates readOnly={readOnly} />
    </MemoryRouter>,
  );

describe("Sales Library → My templates", () => {
  beforeEach(() => {
    api.save.mockReset();
    api.save.mockImplementation(async () => api.page);
  });

  it("shows the default, and Personalized can't be switched on with nothing written", () => {
    api.page = { templates: [row()] };
    show();
    expect(screen.getByText("Default")).toBeTruthy();
    expect(screen.getByText("Write the minutes.")).toBeTruthy();
    expect((screen.getByRole("switch", { name: "Personalized: Follow-up or minutes" }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByText("Write your wording to switch Personalized on.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Save" })).toBeNull();
  });

  it("saves the rep's wording with Personalized on", async () => {
    api.page = { templates: [row()] };
    show();
    fireEvent.change(screen.getByLabelText("My wording: Follow-up or minutes"), { target: { value: "Three things I heard." } });
    fireEvent.click(screen.getByRole("switch", { name: "Personalized: Follow-up or minutes" }));
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(api.save).toHaveBeenCalledWith("deal.mom", { text: "Three things I heard.", personalized: true }));
  });

  it("keeps the wording when Personalized is switched off", async () => {
    api.page = { templates: [row({ text: "Three things I heard.", personalized: true })] };
    show();
    expect(screen.getByText("Personalized")).toBeTruthy();
    fireEvent.click(screen.getByRole("switch", { name: "Personalized: Follow-up or minutes" }));
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(api.save).toHaveBeenCalledWith("deal.mom", { text: "Three things I heard.", personalized: false }));
  });

  it("is read-only while viewing as someone else", () => {
    api.page = { templates: [row({ text: "Mine.", personalized: true })] };
    show(true);
    expect((screen.getByLabelText("My wording: Follow-up or minutes") as HTMLTextAreaElement).disabled).toBe(true);
    expect((screen.getByRole("switch", { name: "Personalized: Follow-up or minutes" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("lists the kinds under the stage of a deal, and searches the kind, what it's for and the rep's own words", () => {
    api.page = {
      templates: [
        row({ kind: "deal.intro_email", group: "Booking and before the meeting", title: "Intro email once the meeting is booked", purpose: "Confirms the meeting." }),
        row({ title: "Follow-up and minutes of the meeting (MOM)", text: "Three things I heard." }),
        row({ kind: "deal.pilot_proposal", group: "Documents you send after a meeting", title: "Pilot proposal", purpose: "A draft pilot proposal." }),
      ],
    };
    show();
    expect(screen.getAllByRole("heading", { level: 3 }).map((heading) => heading.textContent)).toEqual(["Booking and before the meeting", "After a meeting", "Documents you send after a meeting"]);
    const search = screen.getByLabelText("Search my templates");
    fireEvent.change(search, { target: { value: "mom" } });
    expect(screen.getAllByRole("heading", { level: 3 }).map((heading) => heading.textContent)).toEqual(["After a meeting"]);
    fireEvent.change(search, { target: { value: "things heard" } }); // their own wording
    expect(screen.getByText("Follow-up and minutes of the meeting (MOM)")).toBeTruthy();
    expect(screen.queryByText("Pilot proposal")).toBeNull();
    fireEvent.change(search, { target: { value: "pilot" } });
    expect(screen.getByText("Pilot proposal")).toBeTruthy();
    fireEvent.change(search, { target: { value: "zzz" } });
    expect(screen.getByText('Nothing matches "zzz".')).toBeTruthy();
  });

  it("points campaign step templates to Sequences, in the workspace the rep is in", () => {
    api.page = { templates: [row()] };
    show();
    expect((screen.getByRole("link", { name: "Sequences > your campaign" }) as HTMLAnchorElement).getAttribute("href")).toBe("/sequences");
  });

  it("links to Partnerships' own Sequences from a Partnerships page", () => {
    api.page = { templates: [row()] };
    show(false, "/partners/settings/sales-library");
    expect((screen.getByRole("link", { name: "Sequences > your campaign" }) as HTMLAnchorElement).getAttribute("href")).toBe("/partners/sequences");
  });
});
