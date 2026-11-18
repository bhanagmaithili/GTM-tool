import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { RedditConnect } from "./RedditConnect";

const state = vi.hoisted(() => ({ mutate: vi.fn() }));
vi.mock("@/shared/api/generated/marketing-tool-connections/marketing-tool-connections", () => ({
  useConnectReddit: () => ({ isPending: false, mutate: state.mutate }),
}));

const tool = (saved: string[]) => ({ tool: "reddit_ads", fields: ["client_id", "client_secret", "refresh_token", "ad_account_id"].map((name) => ({ name, label: name, secret: name !== "client_id" && name !== "ad_account_id", saved: saved.includes(name), value: null })) }) as never;

describe("RedditConnect", () => {
  it("is disabled until the client id and secret are saved, and says why", () => {
    render(<RedditConnect tool={tool(["client_id"])} />);
    expect(screen.getByRole("button", { name: "Connect Reddit" })).toBeDisabled();
    expect(screen.getByText(/Save the Reddit client id and secret first/)).toBeInTheDocument();
  });

  it("asks the server for the link when pressed", () => {
    state.mutate.mockClear();
    render(<RedditConnect tool={tool(["client_id", "client_secret"])} />);
    fireEvent.click(screen.getByRole("button", { name: "Connect Reddit" }));
    expect(state.mutate).toHaveBeenCalledTimes(1);
  });

  it("offers Reconnect once a login is saved and explains what Reddit sent back", () => {
    render(<RedditConnect tool={tool(["client_id", "client_secret", "refresh_token"])} outcome="declined" />);
    expect(screen.getByRole("button", { name: "Reconnect Reddit" })).toBeEnabled();
    expect(screen.getByText(/was not approved, so nothing changed/)).toBeInTheDocument();
  });
});
