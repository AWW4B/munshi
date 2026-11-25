import { Component } from "react";

/** Top-level safety net so a render error never blanks the whole app. */
export class ErrorBoundary extends Component {
  constructor(props) {
    super(props);
    this.state = { error: null };
  }

  static getDerivedStateFromError(error) {
    return { error };
  }

  render() {
    if (this.state.error) {
      return (
        <div className="error-boundary">
          <h2>Something went wrong</h2>
          <pre>{String(this.state.error?.message ?? this.state.error)}</pre>
          <button className="btn btn--primary" onClick={() => window.location.assign("/")}>
            Reload app
          </button>
        </div>
      );
    }
    return this.props.children;
  }
}
