import { fireEvent, render, screen, within } from "@testing-library/react";
import { useState } from "react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";

import { DetailShell } from "./DetailShell";
import { PeopleMultiSelect } from "./PeopleMultiSelect";
import { PersonSelect } from "./PersonSelect";
import { inRailOrder } from "./sections";

const people = [{ id: "u1", name: "Raghav" }, { id: "u2", name: "Vinay" }, { id: "u3", name: "Harika" }];

function Multi({ start = ["u1"], readOnly = false }: { start?: string[]; readOnly?: boolean }) {
  const [v, setV] = useState(start);
  return <div><PeopleMultiSelect label="Approvers" people={people} value={v} onChange={setV} readOnly={readOnly} /><output aria-label="stored">{v.join(",")}</output></div>;
}

describe("PeopleMultiSelect", () => {
  it("shows the chosen people as chips and removes one with its x", () => {
    render(<Multi start={["u1", "u2"]} />);
    expect(screen.getByText("Raghav")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Remove Vinay" }));
    expect(screen.getByLabelText("stored").textContent).toBe("u1");
    expect(screen.queryByText("Vinay")).toBeNull();
  });
  it("adds a person from the searchable list, with a tick on the chosen ones, and has no checkboxes", () => {
    render(<Multi />);
    fireEvent.click(screen.getByRole("button", { name: /Approvers: add or remove people/ }));
    expect(screen.getByRole("menuitemcheckbox", { name: "Raghav" })).toHaveAttribute("aria-checked", "true");
    fireEvent.change(screen.getByLabelText("Search Approvers"), { target: { value: "har" } });
    expect(screen.queryByRole("menuitemcheckbox", { name: "Vinay" })).toBeNull();
    fireEvent.click(screen.getByRole("menuitemcheckbox", { name: "Harika" }));
    expect(screen.getByLabelText("stored").textContent).toBe("u1,u3");
    expect(document.querySelector('input[type="checkbox"]')).toBeNull();
  });
  it("read only: chips without remove buttons and no dropdown", () => {
    render(<Multi readOnly />);
    expect(screen.getByText("Raghav")).toBeInTheDocument();
    expect(screen.queryByRole("button")).toBeNull();
  });
});

describe("PersonSelect", () => {
  it("is one select with a Not chosen entry", () => {
    let got = "";
    render(<PersonSelect label="Author" people={people} value="" onChange={(v) => { got = v; }} />);
    fireEvent.change(screen.getByLabelText("Author"), { target: { value: "u2" } });
    expect(got).toBe("u2");
    expect(within(screen.getByLabelText("Author")).getByText("Not chosen")).toBeInTheDocument();
  });
});

describe("section rail", () => {
  const mk = (...labels: string[]) => labels.map((l) => ({ id: l, label: l, node: <p>{l} body</p> }));
  it("orders Summary first, the spec's core next, the type's own after, Notifications, New flow and Advanced last", () => {
    const out = inRailOrder(mk("Notifications", "Content template", "Workflow steps", "Identity", "Summary", "Destination and publishing", "People and approval", "Output goal and schedule", "Result goals", "Advanced", "New flow")).map((s) => s.label);
    expect(out).toEqual(["Summary", "Identity", "Output goal and schedule", "Result goals", "People and approval", "Workflow steps", "Content template", "Destination and publishing", "Notifications", "New flow", "Advanced"]);
  });
  it("shows one section at a time, switches from the rail, and offers Back", () => {
    render(<MemoryRouter><DetailShell header={<h1>Blog articles</h1>} sections={mk("Summary", "Workflow steps")} /></MemoryRouter>);
    expect(screen.getByText("Summary body")).toBeInTheDocument();
    expect(screen.queryByText("Workflow steps body")).toBeNull();
    fireEvent.click(within(screen.getByRole("navigation", { name: "Sections" })).getByRole("button", { name: "Workflow steps" }));
    expect(screen.getByText("Workflow steps body")).toBeInTheDocument();
    expect(screen.queryByText("Summary body")).toBeNull();
    expect(screen.getByRole("link", { name: /Back to Channels/ })).toHaveAttribute("href", "/marketing/workflows");
  });
  it("the narrow-screen dropdown also switches the section", () => {
    render(<MemoryRouter><DetailShell header={<h1>x</h1>} sections={mk("Summary", "Workflow steps")} /></MemoryRouter>);
    fireEvent.change(screen.getByLabelText("Section"), { target: { value: "Workflow steps" } });
    expect(screen.getByText("Workflow steps body")).toBeInTheDocument();
  });
});
