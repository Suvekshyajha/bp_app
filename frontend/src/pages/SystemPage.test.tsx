import { act, cleanup, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import * as api from "../api";
import type { ServiceAnswer } from "../services/systemMetrics";
import { SystemPage } from "./SystemPage";

vi.mock("../api", async (original) => ({ ...(await original<typeof import("../api")>()), getSystemMetrics: vi.fn() }));

const look = vi.mocked(api.getSystemMetrics);
const answers = (calls: number, state: "closed" | "open" = "closed"): ServiceAnswer[] => [
  { id: "llm", status: "up", metrics: {
    service: "llm", uptime_seconds: 300, bucket_bounds: [1], caches: {}, tokens: [{ step: "answer", model: "llama", calls, prompt: 900, completion: 100 }],
    providers: { groq: { limit: 8, in_flight: 0, breaker: { state, failures: 0, retry_in_seconds: 9 }, ops: { chat: { calls, outcomes: { ok: calls }, total_seconds: calls, max_seconds: 1, buckets: [calls, 0] } } } },
  } },
];
const onLogout = vi.fn();
const open = async () => {
  render(<MemoryRouter><SystemPage displayName="Asha" onLogout={onLogout} /></MemoryRouter>);
  await act(() => vi.advanceTimersByTimeAsync(10));
};
const later = () => act(() => vi.advanceTimersByTimeAsync(5000));

beforeEach(() => {
  vi.useFakeTimers();
  look.mockReset();
  onLogout.mockReset();
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

describe("the System page", () => {
  it("shows services, outside services and AI use on one page", async () => {
    look.mockResolvedValue(answers(6));
    await open();

    expect(screen.getByRole("heading", { name: "✓ Everything is working" })).toBeTruthy();
    expect(within(screen.getByRole("region", { name: "Our services" })).getByText("LLM service")).toBeTruthy();
    expect(within(screen.getByRole("region", { name: "Outside services" })).getByRole("row", { name: /Groq.*Working.*6.*none/ })).toBeTruthy();
    expect(screen.getByText(/1,000 tokens since the start/)).toBeTruthy();
  });

  it("looks again every few seconds and shows the new calls", async () => {
    look.mockResolvedValueOnce(answers(6)).mockResolvedValue(answers(9));
    await open();
    expect(screen.getByText(/No calls yet/)).toBeTruthy();

    await later();
    expect(screen.getByText(/3 calls in the last 10 minutes, none failed/)).toBeTruthy();
  });

  it("puts what is wrong first, in words", async () => {
    look.mockResolvedValue(answers(6, "open"));
    await open();

    expect(screen.getByRole("heading", { name: "! 1 thing needs a look" })).toBeTruthy();
    expect(screen.getByText("Groq is not answering, so calls to it are stopped. Next try in 9 seconds.")).toBeTruthy();
  });

  it("keeps the last numbers when a look fails, and says so", async () => {
    look.mockResolvedValueOnce(answers(6)).mockRejectedValueOnce(new Error("HTTP 502")).mockResolvedValue(answers(6));
    await open();
    await later();

    expect(screen.getByRole("alert").textContent).toMatch(/Could not reach the server, so these are the numbers from/);
    expect(screen.getByRole("region", { name: "Our services" })).toBeTruthy();

    await later();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("stops asking when the account is not an administrator's", async () => {
    look.mockRejectedValue(new api.NotFoundError());
    await open();
    await later();

    expect(screen.getByRole("alert").textContent).toBe("This page is for administrators.");
    expect(look).toHaveBeenCalledOnce();
  });

  it("goes to the login page when the session is over", async () => {
    look.mockRejectedValue(new api.UnauthorizedError());
    await open();

    expect(onLogout).toHaveBeenCalled();
  });
});
