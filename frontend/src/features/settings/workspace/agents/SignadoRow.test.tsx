import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { SalesNavOverview } from "@/shared/api/generated/model";
import { SignadoRow } from "./SignadoRow";

function show(change: Partial<SalesNavOverview>) {
  render(<SignadoRow view={{ signado_connected: true, signado_last_at: null, signado_stored_30d: 0, signado_problem: null, ...change } as SalesNavOverview} />);
}

describe("SignadoRow", () => {
  it("says when the last delivery came and what was stored", () => {
    show({ signado_last_at: new Date(Date.now() - 2 * 3_600_000).toISOString(), signado_stored_30d: 14 });
    expect(screen.getByText("Connected")).toBeInTheDocument();
    expect(screen.getByText(/Last delivery .* · 14 leads stored in 30 days\./)).toBeInTheDocument();
    expect(screen.getByText(/\/api\/v1\/signals\/webhook\/signado/)).toBeInTheDocument();
  });

  it("says what went wrong, or that the server has no secret yet", () => {
    show({ signado_problem: "The last call's signature didn't match." });
    expect(screen.getByText("Needs a look")).toBeInTheDocument();
    expect(screen.getByText("The last call's signature didn't match.")).toBeInTheDocument();
  });

  it("says nothing gets in until the secret is on the server", () => {
    show({ signado_connected: false });
    expect(screen.getByText("Not connected")).toBeInTheDocument();
    expect(screen.getByText(/SIGNADO_WEBHOOK_SECRET/)).toBeInTheDocument();
  });
});
