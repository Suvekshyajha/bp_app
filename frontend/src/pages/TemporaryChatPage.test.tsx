import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import * as api from "../api";
import { setAsker } from "../services/confirm";
import { connectChatSocket, sendChatRequest, type SocketHandlers } from "../services/chatSocket";
import { TemporaryChatPage } from "./TemporaryChatPage";

vi.mock("../services/chatSocket", () => ({ connectChatSocket: vi.fn(), sendChatRequest: vi.fn() }));
vi.mock("../api", async (original) => ({ ...(await original<typeof import("../api")>()), getDocuments: vi.fn() }));

let handlers: SocketHandlers;
const close = vi.fn();
const asked = vi.fn();
const sent = () => vi.mocked(sendChatRequest).mock.calls.map(([, request]) => request);
const reply = (value: object) => act(() => handlers.onData(JSON.stringify({ conversation_id: sent()[0].conversation_id, ...value })));
const say = (text: string) => {
  fireEvent.change(screen.getByLabelText("Message the assistant"), { target: { value: text } });
  fireEvent.click(screen.getByRole("button", { name: "Send message" }));
};
const open = async () => {
  render(
    <MemoryRouter initialEntries={["/temporary"]}>
      <Routes>
        <Route path="/temporary" element={<TemporaryChatPage displayName="Asha" onLogout={vi.fn()} />} />
        <Route path="*" element={<p>Another page</p>} />
      </Routes>
    </MemoryRouter>,
  );
  act(() => handlers.onOpen());
  await waitFor(() => expect(api.getDocuments).toHaveBeenCalled());
};

beforeEach(() => {
  localStorage.clear();
  sessionStorage.clear();
  vi.mocked(sendChatRequest).mockReset();
  close.mockReset();
  asked.mockReset().mockResolvedValue(true);
  setAsker(asked);
  vi.mocked(api.getDocuments).mockReset().mockResolvedValue([]);
  vi.mocked(connectChatSocket).mockImplementation((given) => {
    handlers = given;
    return { readyState: WebSocket.OPEN, send: vi.fn(), close, addEventListener: vi.fn() } as unknown as WebSocket;
  });
});
afterEach(() => {
  setAsker(null);
  cleanup();
});

it("asks for a temporary answer, keeps one chat for follow-ups and stores nothing in the browser", async () => {
  await open();
  say("my secret");
  reply({ type: "token", content: "Hel" });
  expect(screen.getByText("Hel")).toBeTruthy();
  reply({ type: "done", answer: "Hello **you**", results: [] });
  expect(await screen.findByText("you")).toBeTruthy();
  await screen.findByRole("button", { name: "Send message" });
  say("and then?");

  expect(sent()).toHaveLength(2);
  expect(sent().every((request) => request.temporary === true)).toBe(true);
  expect(sent()[1].conversation_id).toBe(sent()[0].conversation_id);
  expect(JSON.stringify({ ...localStorage }) + JSON.stringify({ ...sessionStorage })).not.toContain("secret");
});

it("offers no button that would save something", async () => {
  await open();
  say("hi");
  reply({ type: "done", answer: "Hello", results: [] });
  await screen.findByText("Hello");

  expect(screen.queryByRole("button", { name: /forget|flashcard|edit|regenerate|upload|attach/i })).toBeNull();
});

it("a failed question can be sent again under the same id", async () => {
  await open();
  say("hi");
  reply({ error: "The model is busy." });
  fireEvent.click(await screen.findByRole("button", { name: "Try again" }));

  await waitFor(() => expect(sent()).toHaveLength(2));
  expect(sent()[1]).toEqual(sent()[0]);
});

it("asks before it is lost, stays after a no, and closes the connection after a yes", async () => {
  await open();
  say("hi");
  reply({ type: "done", answer: "Hello", results: [] });
  await screen.findByText("Hello");

  asked.mockResolvedValueOnce(false);
  fireEvent.click(screen.getByRole("link", { name: "Library" }));
  await waitFor(() => expect(asked).toHaveBeenCalledTimes(1));
  expect(screen.getByText("Hello")).toBeTruthy();

  fireEvent.click(screen.getByRole("link", { name: "Library" }));
  expect(await screen.findByText("Another page")).toBeTruthy();
  expect(close).toHaveBeenCalledWith(1000, expect.any(String));
});

it("sends the ticked documents", async () => {
  vi.mocked(api.getDocuments).mockResolvedValue([{ id: "d1", filename: "leave.md", status: "ready" }] as never);
  await open();
  fireEvent.click(await screen.findByLabelText("leave.md"));
  say("how many days?");

  expect(sent()[0].document_ids).toEqual(["d1"]);
});
