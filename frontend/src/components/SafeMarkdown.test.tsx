import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { withoutCitations } from "./citations";
import { SafeMarkdown } from "./SafeMarkdown";

afterEach(cleanup);

describe("SafeMarkdown", () => {
  it("shows headings, lists and bold", () => {
    render(<SafeMarkdown text={"### Osmosis\n\n- **Water** moves"} />);

    expect(screen.getByRole("heading", { level: 3, name: "Osmosis" })).toBeTruthy();
    expect(screen.getByRole("listitem").textContent).toBe("Water moves");
  });

  it("never makes an image, a link or an element from the text", () => {
    const { container } = render(
      <SafeMarkdown text={"![x](https://evil.example/a.png) [go](javascript:alert(1)) [b](https://b.example) <b onclick='x'>raw</b>"} />,
    );

    expect(container.querySelector("img, a, b")).toBeNull();
    expect(container.textContent).toContain("[image: x]");
    expect(container.textContent).toContain("b (https://b.example)");
  });

  it("turns a label into a button for its source, and leaves one with no source as text", () => {
    const source = { id: "1", payload: { document_id: "d1", filename: "Notes.pdf", content: "Water moves." } };
    const { container } = render(<SafeMarkdown text="Water moves [C1]. Other [C4]." sources={[source]} />);

    expect(screen.getAllByRole("button")).toHaveLength(1);
    expect(container.textContent).toContain("[C4]");
  });
});

describe("withoutCitations", () => {
  it("takes the labels out and leaves code alone", () => {
    expect(withoutCitations("Water moves [C1]. It is slow [C1, C2].\n\n`a[C1]`")).toBe("Water moves. It is slow.\n\n`a[C1]`");
  });
});
