// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { ChatMessage } from "../types";
import { MessageList } from "./MessageList";
import { WebSearchSwitch } from "./WebSearchSwitch";
import { webModeToSend } from "./webMode";

afterEach(cleanup);

describe("web search switch", () => {
  it("sends nothing while it is off", () => {
    expect(webModeToSend("off")).toEqual({});
    expect(webModeToSend("auto")).toEqual({ web_mode: "auto" });
    expect(webModeToSend("always")).toEqual({ web_mode: "always" });
  });

  it("shows three choices and reports the one picked", () => {
    const change = vi.fn();
    render(<WebSearchSwitch value="off" onChange={change} />);
    const group = screen.getByRole("radiogroup", { name: "Web search" });
    expect(group).toBeTruthy();
    expect(screen.getByRole<HTMLInputElement>("radio", { name: "Off" }).checked).toBe(true);
    fireEvent.click(screen.getByRole("radio", { name: "Once" }));
    expect(change).toHaveBeenCalledWith("always");
  });

  it("offers no web search under an answer unless one is handed in", () => {
    window.HTMLElement.prototype.scrollIntoView = () => {};
    const messages: ChatMessage[] = [
      { id: "q", role: "user", content: "what is rain", createdAt: "2026-12-03T10:00:00Z" },
      { id: "a", role: "assistant", content: "Water.", createdAt: "2026-12-03T10:00:01Z" },
    ];
    render(
      <MessageList messages={messages} isSending={false} historyStatus="ready" hasEarlier={false}
        loadingEarlier={false} onLoadEarlier={() => {}} onReload={() => {}} onRetry={() => {}}
        onEdit={() => true} onRegenerate={() => {}} actionsDisabled={false} onPrompt={() => {}} />,
    );
    expect(screen.queryByRole("button", { name: "Search the web" })).toBeNull();
  });
});
