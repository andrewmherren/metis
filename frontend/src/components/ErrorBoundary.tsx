import { Component, type ErrorInfo, type ReactNode } from "react";

import { reportError } from "../lib/errorReport";

/** If a page crashes while drawing, say so plainly instead of a blank screen, and report it
 * (TECH_SPEC D87). */
export default class ErrorBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError(): { failed: boolean } {
    return { failed: true };
  }

  componentDidCatch(error: Error, info: ErrorInfo): void {
    reportError("render", error, info.componentStack ?? "");
  }

  render(): ReactNode {
    if (!this.state.failed) return this.props.children;
    return (
      <div className="card home" role="alert">
        <h1>Something went wrong</h1>
        <p>The page hit a problem. It's been reported. Reloading usually fixes it.</p>
        <button type="button" onClick={() => window.location.reload()}>
          Reload
        </button>
      </div>
    );
  }
}
