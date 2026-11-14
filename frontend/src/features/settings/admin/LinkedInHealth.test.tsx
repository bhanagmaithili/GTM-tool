import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { LinkedInHealth } from "./LinkedInHealth";

const api = vi.hoisted(() => ({ data: undefined as unknown }));

vi.mock("@/shared/api/generated/linkedin-send/linkedin-send", () => ({ useGetLinkedinSendSettings: () => ({ data: api.data }) }));

const person = (name: string, warnings: { type: string; detail: string | null; at: string }[]) => ({ user: { id: name, name }, warnings });

describe("LinkedIn warnings card", () => {
  it("lists what LinkedIn showed a rep in plain words, with no pause wording", () => {
    api.data = { people: [person("Ada", [{ type: "captcha", detail: "Watchtower paused for 24 hours", at: "2026-11-13T10:00:00Z" }]), person("Bo", [])] };
    const { container } = render(
      <MemoryRouter>
        <LinkedInHealth />
      </MemoryRouter>,
    );
    expect(screen.getByText("LinkedIn warnings this week")).toBeTruthy();
    expect(screen.getByText(/LinkedIn showed Ada a CAPTCHA/)).toBeTruthy();
    expect(screen.queryByText(/Bo/)).toBeNull();
    expect(container.textContent ?? "").not.toMatch(/paus|resum|stopped/i);
  });

  it("shows nothing when there are no warnings", () => {
    api.data = { people: [person("Ada", [])] };
    const { container } = render(
      <MemoryRouter>
        <LinkedInHealth />
      </MemoryRouter>,
    );
    expect(container.textContent).toBe("");
  });

  it("has plain wording for each kind of page", () => {
    api.data = {
      people: [
        person("Ada", [{ type: "warning", detail: null, at: "2026-11-13T10:00:00Z" }]),
        person("Bo", [{ type: "limit_page", detail: null, at: "2026-11-13T11:00:00Z" }]),
        person("Cy", [{ type: "restricted", detail: null, at: "2026-11-13T12:00:00Z" }]),
      ],
    };
    render(
      <MemoryRouter>
        <LinkedInHealth />
      </MemoryRouter>,
    );
    expect(screen.getByText(/LinkedIn showed Ada a warning/)).toBeTruthy();
    expect(screen.getByText(/LinkedIn showed Bo its weekly invitation limit/)).toBeTruthy();
    expect(screen.getByText(/LinkedIn showed Cy a restricted-account notice/)).toBeTruthy();
  });
});
