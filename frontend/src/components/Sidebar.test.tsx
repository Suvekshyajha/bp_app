import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Sidebar } from "./Sidebar";

afterEach(cleanup);

function show(answering: boolean) {
  render(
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
}

describe("the Library link", () => {
  it("opens the Library", () => {
    show(false);

    expect(screen.getByRole("link", { name: "Library" }).getAttribute("href")).toBe("/library");
  });

  it("cannot be used while an answer is being written", () => {
    show(true);

    expect(screen.queryByRole("link", { name: "Library" })).toBeNull();
    const button = screen.getByRole("button", { name: "Library" }) as HTMLButtonElement;
    expect(button.disabled).toBe(true);
    expect(button.title).toBe("Wait for the answer to finish");
  });
});
