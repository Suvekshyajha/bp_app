import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ContinuedFromLink } from "./ContinuedFromLink";

afterEach(cleanup);

describe("ContinuedFromLink", () => {
  it("links back to the earlier chat by its title", () => {
    const onOpen = vi.fn();
    render(<ContinuedFromLink continuedFrom="old" title="Explain REST API" onOpen={onOpen} />);

    fireEvent.click(screen.getByText("Continued from: Explain REST API"));

    expect(onOpen).toHaveBeenCalledWith("old");
  });

  it("falls back to a plain name when the title is not known", () => {
    render(<ContinuedFromLink continuedFrom="old" onOpen={vi.fn()} />);

    expect(screen.getByText("Continued from: the earlier chat")).toBeTruthy();
  });

  it("renders nothing when there is no earlier chat", () => {
    const { container } = render(<ContinuedFromLink continuedFrom={null} onOpen={vi.fn()} />);

    expect(container.innerHTML).toBe("");
  });
});
