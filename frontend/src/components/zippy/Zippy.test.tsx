import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useEffect } from "react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { ZippyMessage } from "../../lib/api";
import { ZippyComposer } from "./ZippyComposer";
import { ZippyProvider, useZippy } from "./ZippyContext";
import { ZippyLauncher } from "./ZippyLauncher";
import { ZippyMessageBubble } from "./ZippyMessageBubble";
import { ZippyPanel } from "./ZippyPanel";

const api = vi.hoisted(() => ({
  send: vi.fn(),
  listConversations: vi.fn(),
  getConversation: vi.fn(),
  getCompanies: vi.fn(),
  confirmAction: vi.fn(),
  cancelAction: vi.fn(),
}));

vi.mock("../../lib/api", () => ({
  zippyApi: api,
  knowledgeApi: { status: vi.fn().mockResolvedValue(null) },
  personalEmailSyncApi: { getStatus: vi.fn().mockResolvedValue({ connected: false }) },
}));

function message(overrides: Partial<ZippyMessage>): ZippyMessage {
  return {
    id: overrides.id ?? `m-${Math.random()}`,
    conversation_id: "c-old",
    role: "assistant",
    content: "",
    created_at: "2026-10-25T10:00:00Z",
    ...overrides,
  };
}

const OLD_CHAT = { id: "c-old", title: "Old chat", summary: null, message_count: 2, created_at: "2026-10-24T10:00:00Z", updated_at: "2026-10-24T10:00:00Z" };

function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((r) => (resolve = r));
  return { promise, resolve };
}

function renderPanel() {
  return render(
    <MemoryRouter>
      <ZippyProvider>
        <ZippyPanel open onClose={() => {}} />
      </ZippyProvider>
    </MemoryRouter>,
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  // jsdom has no layout; the panel scrolls the thread on new messages.
  Element.prototype.scrollTo = vi.fn();
  api.listConversations.mockResolvedValue([OLD_CHAT]);
  api.getCompanies.mockResolvedValue([]);
  window.__aircallDial = vi.fn();
});

describe("Zippy message links", () => {
  it("never renders a javascript: link from model output", () => {
    const { container } = render(
      <MemoryRouter>
        <ZippyMessageBubble
          message={message({ content: "[click me](javascript:alert(document.cookie)) and [docs](https://example.com/a)" })}
        />
      </MemoryRouter>,
    );
    // The label survives as plain text; no anchor carries the script.
    expect(screen.getByText(/click me/).closest("a")).toBeNull();
    expect(container.querySelectorAll("a").length).toBe(1);
    expect(screen.getByText("docs").closest("a")).toHaveAttribute("href", "https://example.com/a");
  });
});

describe("Zippy proposal card", () => {
  const pending = {
    type: "pending_action" as const,
    action_id: "a1",
    kind: "deal_update" as const,
    status: "pending" as const,
    deal_name: "Acme",
    changes: [{ field: "stage", label: "Stage", from: "demo_done", value: "poc_agreed" }],
  };

  it("confirms through the handler, not by sending a chat message", async () => {
    const onConfirm = vi.fn().mockResolvedValue(undefined);
    render(
      <MemoryRouter>
        <ZippyMessageBubble message={message({ id: "m1", artifacts: [pending] })} onConfirmAction={onConfirm} onCancelAction={vi.fn()} />
      </MemoryRouter>,
    );
    expect(screen.getByText("Update Acme")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Confirm update" }));
    expect(onConfirm).toHaveBeenCalledWith("m1", "a1");
  });

  it("shows the outcome instead of buttons once applied", () => {
    render(
      <MemoryRouter>
        <ZippyMessageBubble message={message({ artifacts: [{ ...pending, status: "applied" }] })} />
      </MemoryRouter>,
    );
    expect(screen.getByText(/Deal updated/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Confirm update" })).toBeNull();
  });
});

describe("Zippy panel", () => {
  it("keeps a late reply out of the chat the user switched to", async () => {
    const pendingSend = deferred<{ conversation_id: string; message: ZippyMessage }>();
    api.send.mockReturnValue(pendingSend.promise);
    api.getConversation.mockResolvedValue({ ...OLD_CHAT, messages: [message({ content: "Earlier answer" })] });
    const user = userEvent.setup();
    renderPanel();

    await user.type(screen.getByRole("textbox"), "hello{Enter}");
    expect(api.send).toHaveBeenCalledTimes(1);

    await user.click(screen.getByRole("button", { name: "Chat history" }));
    await user.click(await screen.findByText("Old chat"));
    expect(await screen.findByText("Earlier answer")).toBeInTheDocument();

    await act(async () => {
      pendingSend.resolve({
        conversation_id: "c-new",
        message: message({ conversation_id: "c-new", content: "Reply for the new chat" }),
      });
    });

    expect(screen.queryByText("Reply for the new chat")).toBeNull();
    expect(screen.getByText("Earlier answer")).toBeInTheDocument();
    expect(api.getConversation).not.toHaveBeenCalledWith("c-new");
  });

  it("dials only from the live reply, never when an old chat loads", async () => {
    const dial = { type: "aircall_dial" as const, phone: "+15550001111", contact_name: "Anil Kapoor" };
    api.getConversation.mockResolvedValue({
      ...OLD_CHAT,
      messages: [message({ content: "Calling Anil Kapoor", artifacts: [dial] })],
    });
    api.send.mockResolvedValue({
      conversation_id: "c-old",
      message: message({ content: "Calling again", artifacts: [dial] }),
    });
    const user = userEvent.setup();
    renderPanel();

    await user.click(screen.getByRole("button", { name: "Chat history" }));
    await user.click(await screen.findByText("Old chat"));
    expect(await screen.findByText("Calling Anil Kapoor")).toBeInTheDocument();
    expect(window.__aircallDial).not.toHaveBeenCalled();

    await user.type(screen.getByRole("textbox"), "call him again{Enter}");
    await screen.findByText("Calling again");
    expect(window.__aircallDial).toHaveBeenCalledTimes(1);
    expect(window.__aircallDial).toHaveBeenCalledWith("+15550001111", "Anil Kapoor");
  });
});

describe("Zippy composer", () => {
  it("refuses an image over the size cap", async () => {
    const { container } = render(<ZippyComposer onSubmit={vi.fn()} />);
    const input = container.querySelector('input[type="file"]') as HTMLInputElement;
    const big = new File([new Uint8Array(4 * 1024 * 1024)], "huge.png", { type: "image/png" });
    fireEvent.change(input, { target: { files: [big] } });
    expect(await screen.findByRole("alert")).toHaveTextContent(/under 3.5 MB/);
    expect(screen.queryByRole("button", { name: "Remove image" })).toBeNull();
  });
});

describe("Zippy Escape handling", () => {
  function OpenOnMount() {
    const { setOpen } = useZippy();
    useEffect(() => setOpen(true), [setOpen]);
    return null;
  }

  function panelShown() {
    return document.getElementById("zippy-panel")?.style.display !== "none";
  }

  it("leaves Zippy open when another dialog owns Escape, closes it from inside Zippy", async () => {
    render(
      <MemoryRouter>
        <ZippyProvider>
          <OpenOnMount />
          <div role="dialog" aria-label="Edit deal">
            <input aria-label="deal name" />
          </div>
          <ZippyLauncher />
        </ZippyProvider>
      </MemoryRouter>,
    );
    await waitFor(() => expect(panelShown()).toBe(true));

    fireEvent.keyDown(screen.getByLabelText("deal name"), { key: "Escape" });
    expect(panelShown()).toBe(true);

    fireEvent.keyDown(screen.getByPlaceholderText(/Ask Zippy anything/), { key: "Escape" });
    await waitFor(() => expect(panelShown()).toBe(false));
  });
});
