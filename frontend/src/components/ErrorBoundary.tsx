import { Component, type ErrorInfo, type ReactNode } from "react";

type Props = { children: ReactNode };
type State = { error: Error | null };

export default class ErrorBoundary extends Component<Props, State> {
  state: State = { error: null };

  static getDerivedStateFromError(error: Error): State {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error("UI error:", error, info);
  }

  render() {
    if (this.state.error) {
      return (
        <div className="card">
          <h2>حدث خطأ غير متوقع</h2>
          <p className="muted">{this.state.error.message}</p>
          <button className="btn" type="button" onClick={() => this.setState({ error: null })}>
            إعادة المحاولة
          </button>
        </div>
      );
    }
    return this.props.children;
  }
}
