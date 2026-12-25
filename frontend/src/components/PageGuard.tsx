import { Component, type ReactNode } from "react";

// When a part of the page fails while it is drawn, React removes everything and leaves a white screen. This
// says what happened and offers a way on instead. (Only a class component can catch such an error.)
export class PageGuard extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  render() {
    if (!this.state.failed) return this.props.children;

    return (
      <main className="page-guard" role="alert">
        <h1>Something went wrong on this page</h1>
        <p>What you saved is safe. Reload the page to go on.</p>
        <button type="button" onClick={() => window.location.reload()}>
          Reload
        </button>
      </main>
    );
  }
}
