/**
 * Global error boundary — catches runtime errors anywhere in the React
 * tree so a single broken component doesn't blank the whole app. Shows a
 * minimal "Something went wrong" panel with a Reload button and the
 * error message, plus logs the full stack to the console for debugging.
 */
import { Component, ErrorInfo, ReactNode } from "react";

interface Props {
  children: ReactNode;
}

interface State {
  error: Error | null;
}

export class ErrorBoundary extends Component<Props, State> {
  state: State = { error: null };

  static getDerivedStateFromError(error: Error): State {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo): void {
    // eslint-disable-next-line no-console
    console.error("ErrorBoundary caught:", error, info.componentStack);
  }

  render() {
    if (this.state.error) {
      return (
        <div
          role="alert"
          className="min-h-screen flex items-center justify-center bg-bg p-4"
        >
          <div className="max-w-md w-full rounded-lg border border-red bg-red/10 p-6">
            <h1 className="text-lg font-semibold text-red mb-2">
              Something went wrong
            </h1>
            <p className="text-sm text-text mb-4 font-mono break-words">
              {this.state.error.message || String(this.state.error)}
            </p>
            <p className="text-xs text-muted mb-4">
              Full stack trace logged to the browser console.
            </p>
            <div className="flex gap-2">
              <button
                onClick={() => {
                  this.setState({ error: null });
                }}
                className="rounded border border-border px-3 py-2 text-sm"
              >
                Try again
              </button>
              <button
                onClick={() => window.location.reload()}
                className="rounded bg-accent px-3 py-2 text-white text-sm font-medium"
              >
                Reload page
              </button>
            </div>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}
