import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ask } from "../services/confirm";
import { ConfirmDialog } from "./ConfirmDialog";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const question = { title: "Delete this record?", text: "This cannot be undone.", action: "Delete", danger: true };

describe("the confirm window", () => {
  it.each([["Delete", true], ["Cancel", false]] as const)("%s answers %s and closes it", async (button, answer) => {
    render(<ConfirmDialog />);
    const answered = ask(question);

    const box = await screen.findByRole("alertdialog", { name: "Delete this record?" });
    expect(box.textContent).toContain("This cannot be undone.");
    fireEvent.click(screen.getByRole("button", { name: button }));

    expect(await answered).toBe(answer);
    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
  });

  it("asks one question at a time: a second one is a no", async () => {
    render(<ConfirmDialog />);
    void ask(question);

    expect(await ask({ title: "Another?", action: "Yes" })).toBe(false);
    expect(await screen.findByText("Delete this record?")).toBeTruthy();
  });

  it("answers no when the page goes away, and the browser asks when there is no window", async () => {
    const { unmount } = render(<ConfirmDialog />);
    const answered = ask(question);
    unmount();
    expect(await answered).toBe(false);

    const native = vi.spyOn(window, "confirm").mockReturnValue(true);
    expect(await ask(question)).toBe(true);
    expect(native.mock.calls[0][0]).toBe("Delete this record?\n\nThis cannot be undone.");
  });
});
