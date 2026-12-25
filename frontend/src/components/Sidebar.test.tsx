import { cleanup, render, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Sidebar } from "./Sidebar";

afterEach(cleanup);

// Returns queries limited to the sidebar that was rendered here, so a test can only find what this
// sidebar shows, never something left over from another test or another part of the page.
function show(answering: boolean) {
  const { container } = render(
    <MemoryRouter>
      <Sidebar
        conversations={[]}
        selectedId=""
        displayName="A"
        locked={false}
        answering={answering}
        status="ready"
        hasMore={false}
        loadingMore={false}
        onNew={vi.fn()}
        onSelect={vi.fn()}
        onDelete={vi.fn()}
        onLoadMore={vi.fn()}
        onReload={vi.fn()}
        onLogout={vi.fn()}
      />
    </MemoryRouter>,
  );

  return within(container);
}

describe("the Library link", () => {
  it("opens the Library", () => {
    const sidebar = show(false);

    expect(sidebar.getByRole("link", { name: "Library" }).getAttribute("href")).toBe("/library");
  });

  it("cannot be used while an answer is being written", () => {
    const sidebar = show(true);

    expect(sidebar.queryByRole("link", { name: "Library" })).toBeNull();
    const button = sidebar.getByRole("button", { name: "Library" }) as HTMLButtonElement;
    expect(button.disabled).toBe(true);
    expect(button.title).toBe("Wait for the answer to finish");
  });
});

describe("the Study link", () => {
  it("opens Study, and cannot be used while an answer is being written", () => {
    expect(show(false).getByRole("link", { name: "Study" }).getAttribute("href")).toBe("/study");
    expect((show(true).getByRole("button", { name: "Study" }) as HTMLButtonElement).disabled).toBe(true);
  });
});

describe("the account link", () => {
  it("opens the account page", () => {
    const sidebar = show(false);

    expect(sidebar.getByRole("link", { name: /Account settings$/ }).getAttribute("href")).toBe("/account");
  });

  it("is plain text while an answer is being written, so leaving cannot cut it off", () => {
    const sidebar = show(true);

    expect(sidebar.queryByRole("link", { name: /Account settings$/ })).toBeNull();
    expect(sidebar.getByText("Account settings")).toBeTruthy();
  });
});
