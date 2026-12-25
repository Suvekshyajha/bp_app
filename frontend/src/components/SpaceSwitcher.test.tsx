import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import * as api from "../api";
import { MoveToSpace } from "./MoveToSpace";
import { SpaceProvider } from "./SpaceProvider";
import { SpaceSwitcher } from "./SpaceSwitcher";

vi.mock("../api", async (original) => ({
  ...(await original<typeof import("../api")>()),
  getSpaces: vi.fn(), createSpace: vi.fn(), renameSpace: vi.fn(), deleteSpace: vi.fn(),
  moveConversation: vi.fn(), moveDocument: vi.fn(), moveTrackerList: vi.fn(), moveJournalEntry: vi.fn(),
}));

const EXAMS = { id: "s1", name: "Exams" };
const HOME = { id: "s2", name: "Home" };

beforeEach(() => {
  localStorage.clear();
  vi.mocked(api.getSpaces).mockResolvedValue([EXAMS, HOME]);
});

afterEach(cleanup);

const open = (page = <SpaceSwitcher />) => render(<SpaceProvider userId="u1" onAuthError={vi.fn()}>{page}</SpaceProvider>);
const picker = () => screen.getByRole<HTMLSelectElement>("combobox", { name: "Space" });
const options = (box: HTMLSelectElement) => [...box.options].map((option) => option.text);

describe("the switcher", () => {
  it("lists All spaces first, then the spaces, and switches", async () => {
    open();
    await screen.findByRole("option", { name: "Home" });
    expect(options(picker())).toEqual(["All spaces", "Exams", "Home"]);
    expect(picker().value).toBe("");

    fireEvent.change(picker(), { target: { value: "s2" } });
    expect(picker().value).toBe("s2");
    fireEvent.change(picker(), { target: { value: "" } });
    expect(picker().value).toBe("");
  });

  it("offers only All spaces and Create a space when there are none", async () => {
    vi.mocked(api.getSpaces).mockResolvedValue([]);
    open();
    await waitFor(() => expect(api.getSpaces).toHaveBeenCalled());

    expect(options(picker())).toEqual(["All spaces"]);
    expect(screen.getByRole("button", { name: "Create a space" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Manage spaces" })).toBeNull();
  });

  it("cannot be used while an answer is being written", async () => {
    open(<SpaceSwitcher disabled />);
    await screen.findByRole("option", { name: "Home" });

    expect(picker().disabled).toBe(true);
    expect(screen.getByRole<HTMLButtonElement>("button", { name: "Manage spaces" }).disabled).toBe(true);
  });
});

describe("managing spaces", () => {
  async function manage() {
    open();
    fireEvent.click(await screen.findByRole("button", { name: "Manage spaces" }));
    return within(screen.getByRole("dialog", { name: "Your spaces" }));
  }

  it("creates a space and lists it", async () => {
    const box = await manage();
    vi.mocked(api.createSpace).mockResolvedValue({ id: "s3", name: "Work" });
    vi.mocked(api.getSpaces).mockResolvedValue([EXAMS, HOME, { id: "s3", name: "Work" }]);
    fireEvent.change(box.getByLabelText("New space name"), { target: { value: "  Work " } });
    fireEvent.click(box.getByRole("button", { name: "Create" }));

    await screen.findByRole("option", { name: "Work" });
    expect(api.createSpace).toHaveBeenCalledWith("Work");
    expect(box.getByLabelText<HTMLInputElement>("New space name").value).toBe("");
  });

  it("shows why a name was refused and keeps what was typed", async () => {
    const box = await manage();
    vi.mocked(api.createSpace).mockRejectedValue(new Error("You already have a space with that name."));
    fireEvent.change(box.getByLabelText("New space name"), { target: { value: "Exams" } });
    fireEvent.click(box.getByRole("button", { name: "Create" }));

    expect((await box.findByRole("alert")).textContent).toBe("You already have a space with that name.");
    expect(box.getByLabelText<HTMLInputElement>("New space name").value).toBe("Exams");
  });

  it("renames a space", async () => {
    const box = await manage();
    vi.mocked(api.renameSpace).mockResolvedValue({ id: "s1", name: "Finals" });
    vi.mocked(api.getSpaces).mockResolvedValue([{ id: "s1", name: "Finals" }, HOME]);
    fireEvent.change(box.getByLabelText("Name of Exams"), { target: { value: "Finals" } });
    fireEvent.click(box.getByRole("button", { name: "Save the name of Exams" }));

    await screen.findByRole("option", { name: "Finals" });
    expect(api.renameSpace).toHaveBeenCalledWith("s1", "Finals");
  });

  it("deletes the active space only when asked twice, and goes back to All", async () => {
    localStorage.setItem("activeSpace.u1", "s1");
    const box = await manage();
    const ask = vi.spyOn(window, "confirm").mockReturnValue(false);
    fireEvent.click(box.getByRole("button", { name: "Delete Exams" }));
    expect(api.deleteSpace).not.toHaveBeenCalled();

    ask.mockReturnValue(true);
    vi.mocked(api.deleteSpace).mockResolvedValue();
    vi.mocked(api.getSpaces).mockResolvedValue([HOME]);
    fireEvent.click(box.getByRole("button", { name: "Delete Exams" }));

    await waitFor(() => expect(options(picker())).toEqual(["All spaces", "Home"]));
    expect(picker().value).toBe("");
    expect(ask.mock.calls[0][0]).toContain("stay");
  });

  it("says when a delete failed and keeps the space", async () => {
    const box = await manage();
    vi.spyOn(window, "confirm").mockReturnValue(true);
    vi.mocked(api.deleteSpace).mockRejectedValue(new Error("Spaces are unavailable. Please try again."));
    fireEvent.click(box.getByRole("button", { name: "Delete Exams" }));

    expect((await box.findByRole("alert")).textContent).toBe("Spaces are unavailable. Please try again.");
    expect(options(picker())).toContain("Exams");
  });
});

describe("moving an item", () => {
  const mover = () => screen.findByRole<HTMLSelectElement>("combobox", { name: "Move notes to a space" });
  const show = (kind: "chat" | "document" | "list" | "entry", spaceId: string | null = null) => {
    const onMoved = vi.fn();
    const onError = vi.fn();
    open(<MoveToSpace kind={kind} id="x" name="notes" spaceId={spaceId} onMoved={onMoved} onError={onError} />);
    return { onMoved, onError };
  };

  it.each([
    ["chat", "moveConversation"], ["document", "moveDocument"], ["list", "moveTrackerList"], ["entry", "moveJournalEntry"],
  ] as const)("moves a %s with its own call", async (kind, call) => {
    vi.mocked(api[call]).mockResolvedValue();
    const { onMoved } = show(kind, "s1");
    const box = await mover();
    expect(options(box)).toEqual(["No space", "Exams", "Home"]);
    expect(box.value).toBe("s1");

    fireEvent.change(box, { target: { value: "s2" } });
    await waitFor(() => expect(onMoved).toHaveBeenCalledWith("s2"));
    expect(api[call]).toHaveBeenCalledWith("x", "s2");

    fireEvent.change(box, { target: { value: "" } });
    await waitFor(() => expect(onMoved).toHaveBeenCalledWith(null));
  });

  it("reports a failed move and stays where it was", async () => {
    vi.mocked(api.moveDocument).mockRejectedValue(new Error("HTTP 503"));
    const { onMoved, onError } = show("document", "s1");
    const box = await mover();
    fireEvent.change(box, { target: { value: "s2" } });

    await waitFor(() => expect(onError).toHaveBeenCalledWith("That could not be moved. Please try again."));
    expect(onMoved).not.toHaveBeenCalled();
    expect(box.value).toBe("s1");
  });

  it("is not offered when there are no spaces", async () => {
    vi.mocked(api.getSpaces).mockResolvedValue([]);
    show("document");
    await waitFor(() => expect(api.getSpaces).toHaveBeenCalled());

    expect(screen.queryByRole("combobox")).toBeNull();
  });

  it("shows no space for an item whose space was deleted", async () => {
    show("document", "gone");
    expect((await mover()).value).toBe("");
  });
});
