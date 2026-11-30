import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Fact } from "../types";

const api = vi.hoisted(() => ({
  getFacts: vi.fn(),
  createFact: vi.fn(),
  updateFact: vi.fn(),
  deleteFact: vi.fn(),
  deleteAllFacts: vi.fn(),
}));

vi.mock("../api", async (original) => ({ ...(await original<object>()), ...api }));

import { FactsTab } from "./FactsTab";

function fact(id: string, content: string, user_edited = false): Fact {
  return {
    id, content, user_edited,
    created_at: "2026-11-01T10:00:00Z", updated_at: "2026-11-01T10:00:00Z",
    conversation_id: null, message_id: null,
  };
}

beforeEach(() => {
  Object.values(api).forEach((fn) => fn.mockReset());
});
afterEach(cleanup);

describe("FactsTab", () => {
  it("lists facts and says where they came from", async () => {
    api.getFacts.mockResolvedValue({ items: [fact("a", "Prefers Python"), fact("b", "Likes tea", true)], proposals: [] });
    render(<FactsTab onAuthError={vi.fn()} />);

    expect(await screen.findByText("Prefers Python")).toBeTruthy();
    expect(screen.getByText("Learned from a chat")).toBeTruthy();
    expect(screen.getByText("Written by you")).toBeTruthy();
  });

  it("adds, edits and deletes a fact", async () => {
    api.getFacts.mockResolvedValue({ items: [fact("a", "Prefers Python")], proposals: [] });
    api.createFact.mockResolvedValue(fact("n", "Is vegetarian", true));
    api.updateFact.mockResolvedValue(fact("a", "Prefers Python 3", true));
    api.deleteFact.mockResolvedValue(undefined);
    render(<FactsTab onAuthError={vi.fn()} />);
    await screen.findByText("Prefers Python");

    fireEvent.change(screen.getByLabelText("New fact"), { target: { value: "Is vegetarian" } });
    fireEvent.click(screen.getByText("Add"));
    expect(await screen.findByText("Is vegetarian")).toBeTruthy();
    expect(api.createFact).toHaveBeenCalledWith("Is vegetarian");

    fireEvent.click(screen.getAllByText("Edit")[1]);
    fireEvent.change(screen.getByLabelText("Edit fact"), { target: { value: "Prefers Python 3" } });
    fireEvent.click(screen.getByText("Save"));
    expect(await screen.findByText("Prefers Python 3")).toBeTruthy();
    expect(api.updateFact).toHaveBeenCalledWith("a", "Prefers Python 3");

    fireEvent.click(screen.getAllByText("Delete")[0]);
    await waitFor(() => expect(screen.queryByText("Prefers Python 3")).toBeNull());
  });

  it("asks before deleting everything", async () => {
    api.getFacts.mockResolvedValue({ items: [fact("a", "Prefers Python")], proposals: [] });
    api.deleteAllFacts.mockResolvedValue(undefined);
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
    render(<FactsTab onAuthError={vi.fn()} />);
    await screen.findByText("Prefers Python");

    fireEvent.click(screen.getByText("Delete all facts"));
    expect(api.deleteAllFacts).not.toHaveBeenCalled();

    confirm.mockReturnValue(true);
    fireEvent.click(screen.getByText("Delete all facts"));
    await waitFor(() => expect(screen.queryByText("Prefers Python")).toBeNull());
    confirm.mockRestore();
  });
});
