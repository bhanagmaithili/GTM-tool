import { Component, type ErrorInfo, type ReactNode } from "react";

import { Button, ErrorState } from "@/shared/ui";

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
}

/**
 * Catches render errors so one bad component can't leave a blank white screen. The app-level one sits outside
 * <Suspense>, so it covers runtime errors as well as lazy chunks that failed to load; route-level ones (App.tsx)
 * catch a page's crash before it reaches it.
 */
export class ErrorBoundary extends Component<Props, State> {
  state: State = { hasError: false };

  static getDerivedStateFromError(): State {
    return { hasError: true };
  }

  componentDidCatch(error: Error, info: ErrorInfo): void {
    console.error("Uncaught render error:", error, info);
  }

  componentDidUpdate(previous: Props): void {
    if (this.state.hasError && previous.resetKey !== this.props.resetKey) this.setState({ hasError: false });
  }

  private reload = () => window.location.reload();
  private retry = () => this.setState({ hasError: false });

  render(): ReactNode {
    if (!this.state.hasError) return this.props.children;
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
