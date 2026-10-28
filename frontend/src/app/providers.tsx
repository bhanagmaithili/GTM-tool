import { QueryClientProvider } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { Toaster } from "sonner";

import { createQueryClient } from "@/shared/api/queryClient";
import { TooltipProvider } from "@/shared/ui";

/** Providers every page needs: data fetching, tooltips and toasts. */
export function AppProviders({ children }: { children: ReactNode }) {
  const [queryClient] = useState(createQueryClient);
  return (
    <QueryClientProvider client={queryClient}>
      <TooltipProvider delayDuration={300}>
        {children}
        {/* Bottom centre keeps toasts clear of the Zippy launcher in the corner. */}
        {createPortal(
          <div>
            <Toaster
              position="bottom-center"
              closeButton
              toastOptions={{
                classNames: {
                  toast: "!rounded-lg !border-line !bg-surface-floating !font-ui !text-sm !text-fg !shadow-pop",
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
