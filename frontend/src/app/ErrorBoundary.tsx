import { Component, type ErrorInfo, type ReactNode } from "react";

import { Button, ErrorState, Spinner } from "@/shared/ui";
import { isStaleChunkError, page, staleChunkReload } from "./chunkRecovery";

interface Props {
  children: ReactNode;
  /**
   * "app" (default) is the last-resort, full-screen fallback around the whole tree. "route" renders inside the page
   * area, so a crash in one page leaves the sidebar and top bar usable.
   */
  variant?: "app" | "route";
  /**
   * When this changes while the fallback shows, the error clears and the children render again: pass the route path
   * so going to another page recovers without a reload. Deliberately not a React `key`, which would remount the page
   * on every search-param change (filters, open panels) even when nothing failed.
   */
  resetKey?: string;
}

interface State {
  hasError: boolean;
  /** A deploy replaced the page's code while the tab was open: the page is reloading into the new version. */
  updating: boolean;
}

// If the reload into the new version hasn't happened by then, show the error and its Reload button.
const UPDATE_TIMEOUT_MS = 10_000;

function sessionStore(): Pick<Storage, "getItem" | "setItem"> {
  return { getItem: (key) => window.sessionStorage.getItem(key), setItem: (key, value) => window.sessionStorage.setItem(key, value) };
}

/** Shown while the tab reloads into a newer version of the CRM, instead of an error that isn't one. */
function Updating({ fullScreen }: { fullScreen: boolean }) {
  return (
    <div role="status" className={fullScreen ? "fixed inset-0 grid place-items-center bg-surface font-ui" : "grid min-h-64 place-items-center p-6"}>
      <p className="flex items-center gap-2 text-sm text-fg-muted">
        <Spinner /> Updating to the latest version…
      </p>
    </div>
  );
}

/**
 * Catches render errors so one bad component can't leave a blank white screen. The app-level one sits outside
 * <Suspense>, so it covers runtime errors as well as lazy chunks that failed to load; route-level ones (App.tsx)
 * catch a page's crash before it reaches it.
 */
export class ErrorBoundary extends Component<Props, State> {
  state: State = { hasError: false, updating: false };
  private timer: number | undefined;

  static getDerivedStateFromError(error: unknown): State {
    return { hasError: true, updating: isStaleChunkError(error) };
  }

  componentDidCatch(error: Error, info: ErrorInfo): void {
    if (!isStaleChunkError(error)) {
      console.error("Uncaught render error:", error, info);
      return;
    }
    // A new deploy, not a crash: reload into it (the preload handler may have started already).
    if (staleChunkReload(sessionStore(), () => page.reload()) === "failed") this.setState({ updating: false });
    else this.timer = window.setTimeout(() => this.setState({ updating: false }), UPDATE_TIMEOUT_MS);
  }

  componentDidUpdate(previous: Props): void {
    if (this.state.hasError && previous.resetKey !== this.props.resetKey) this.setState({ hasError: false, updating: false });
  }

  componentWillUnmount(): void {
    window.clearTimeout(this.timer);
  }

  private reload = () => window.location.reload();
  private retry = () => this.setState({ hasError: false, updating: false });

  render(): ReactNode {
    if (!this.state.hasError) return this.props.children;
    if (this.state.updating) return <Updating fullScreen={this.props.variant !== "route"} />;
    if (this.props.variant === "route") {
      return (
        <ErrorState
          title="This page hit an error"
          description="The rest of the app still works: use the menu to go elsewhere, or try this page again."
          action={
            <div className="flex gap-2">
              <Button size="sm" onClick={this.retry}>
                Try again
              </Button>
              <Button size="sm" variant="primary" onClick={this.reload}>
                Reload
              </Button>
            </div>
          }
        />
      );
    }
    return (
      <div className="fixed inset-0 grid place-items-center overflow-auto bg-surface p-6 font-ui">
        <div className="w-full max-w-md rounded-xl border border-line bg-surface-raised shadow-card">
          <ErrorState
            title="Something went wrong"
            description="An unexpected error stopped this page from loading. Your data is safe: reload to get back to work."
            action={
              <Button variant="primary" onClick={this.reload}>
                Reload
              </Button>
            }
          />
        </div>
      </div>
    );
  }
}

export default ErrorBoundary;
