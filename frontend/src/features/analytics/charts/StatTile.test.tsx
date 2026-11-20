import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { StatTile } from "./StatTile";

const wrap = (node: React.ReactNode) => render(<TooltipProvider>{node}</TooltipProvider>);

describe("a card with a chevron opens from anywhere on it", () => {
  it("opens on a click on its label or empty space, and from the keyboard on the figure; a link inside its detail line does its own thing", async () => {
    const open = vi.fn();
    const own = vi.fn();
    wrap(<StatTile label="Responded" splitLinks onOpen={open} value="8" detail={<button type="button" onClick={own}>2 positive</button>} />);
    await userEvent.click(screen.getByText("Responded"));
    expect(open).toHaveBeenCalledTimes(1);
    await userEvent.click(screen.getByText("2 positive"));
    expect(own).toHaveBeenCalledTimes(1);
    expect(open).toHaveBeenCalledTimes(1);
    screen.getByRole("button", { name: "8" }).focus();
    await userEvent.keyboard("{Enter}");
    expect(open).toHaveBeenCalledTimes(2);
  });

  it("is not clickable at all when there is nothing to open", async () => {
    wrap(<StatTile label="Demos held" splitLinks value="0" />);
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
  });
});
