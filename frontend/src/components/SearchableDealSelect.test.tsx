import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import SearchableDealSelect from "./SearchableDealSelect";

const api = vi.hoisted(() => ({ listAll: vi.fn(), get: vi.fn() }));
vi.mock("../lib/api", () => ({ dealsApi: api }));

const deal = (id: string, name: string, companyId: string) => ({ id, name, company_id: companyId, company_name: `Co ${companyId}`, stage: "demo_done" });

describe("SearchableDealSelect", () => {
  beforeEach(() => {
    api.listAll.mockReset();
    api.get.mockReset();
  });

  it("searches every deal, not just one page of rows", async () => {
    const all = Array.from({ length: 120 }, (_, i) => deal(`d${i}`, `Deal ${i}`, "c1"));
    api.listAll.mockResolvedValue(all);
    const onChange = vi.fn();
    render(<SearchableDealSelect onChange={onChange} placeholder="Select deal" />);
    fireEvent.focus(screen.getByRole("textbox", { name: "Select deal" }));
    await waitFor(() => expect(api.listAll).toHaveBeenCalledWith(undefined));
    fireEvent.change(screen.getByRole("textbox", { name: "Select deal" }), { target: { value: "Deal 119" } });
    fireEvent.click(await screen.findByRole("button", { name: /Deal 119/ }));
    expect(onChange).toHaveBeenCalledWith(expect.objectContaining({ id: "d119" }));
  });

  it("only offers the selected account's deals", async () => {
    api.listAll.mockResolvedValue([deal("d1", "Renewal", "c2")]);
    render(<SearchableDealSelect companyId="c2" onChange={() => {}} placeholder="Select deal" />);
    fireEvent.focus(screen.getByRole("textbox", { name: "Select deal" }));
    await waitFor(() => expect(api.listAll).toHaveBeenCalledWith("c2"));
    expect(await screen.findByRole("button", { name: /Renewal/ })).toBeInTheDocument();
  });

  it("shows a load failure instead of an empty list", async () => {
    api.listAll.mockRejectedValue(new Error("Deals are down"));
    render(<SearchableDealSelect onChange={() => {}} placeholder="Select deal" />);
    fireEvent.focus(screen.getByRole("textbox", { name: "Select deal" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Deals are down");
  });
});
