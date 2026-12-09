import { Component, type ErrorInfo, type ReactNode } from "react";

type Props = { children: ReactNode };
type State = { error: Error | null };

export class ErrorBoundary extends Component<Props, State> {
  state: State = { error: null };

  static getDerivedStateFromError(error: Error): State {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error("ui error", error, info.componentStack);
  }

  render() {
    if (!this.state.error) return this.props.children;
    return (
      <main className="page" role="alert">
        <p className="library-kicker">Something went wrong</p>
        <h1 className="library-title">页面出了点问题。</h1>
        <p className="library-lede">
          {this.state.error.message || "刷新一下再试。"}
        </p>
        <button
          className="primary-button"
          style={{ marginTop: 24 }}
          onClick={() => window.location.reload()}
        >
          刷新页面
        </button>
      </main>
    );
  }
}
