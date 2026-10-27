import { QueryClientProvider } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { Toaster } from "sonner";

import { createQueryClient } from "@/shared/api/queryClient";
import { TooltipProvider } from "@/shared/ui";

/** Providers the rebuilt pages need. They wrap the whole app, legacy pages included. */
export function AppProviders({ children }: { children: ReactNode }) {
  const [queryClient] = useState(createQueryClient);
  return (
    <QueryClientProvider client={queryClient}>
      <TooltipProvider delayDuration={300}>
        {children}
        {/* Bottom centre keeps toasts clear of the Zippy launcher in the corner.
            In <body>, outside #root, so the classic dark-mode inversion skips it;
            data-ui keeps the classic stylesheet's reset (padding: 0) off the toasts. */}
        {createPortal(
          <div data-ui="">
            <Toaster
              position="bottom-center"
              closeButton
              toastOptions={{
                classNames: {
                  toast: "!rounded-lg !border-line !bg-surface !font-ui !text-sm !text-fg !shadow-pop",
                  description: "!text-fg-muted",
                  success: "[&_[data-icon]]:!text-success",
                  error: "[&_[data-icon]]:!text-danger",
                },
              }}
            />
          </div>,
          document.body,
        )}
      </TooltipProvider>
    </QueryClientProvider>
  );
}
