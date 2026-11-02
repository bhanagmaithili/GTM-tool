import "@testing-library/jest-dom/vitest";
import { vi } from "vitest";

// The real editor needs a browser's layout. Its own tests and the converter's cover it, so every other test types into a plain box.
vi.mock("@/shared/ui/MessageEditor", async () => {
  const { createElement, forwardRef } = await import("react");
  return {
    MessageEditor: forwardRef<HTMLTextAreaElement, { id?: string; value: string; onChange: (next: string) => void; onBlur?: () => void; readOnly?: boolean; "aria-label"?: string; "data-tour"?: string }>(function MessageEditor({ id, value, onChange, onBlur, readOnly, "aria-label": label, "data-tour": tour }, ref) {
      return createElement("textarea", { ref, id, value, readOnly, onBlur, "aria-label": label, "data-tour": tour, onChange: (event: { target: { value: string } }) => onChange(event.target.value) });
    }),
  };
});
