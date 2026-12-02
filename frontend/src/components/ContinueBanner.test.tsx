import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ContinueBanner, CONTINUE_AT } from "./ContinueBanner";

afterEach(cleanup);

function setup(props: Partial<Parameters<typeof ContinueBanner>[0]> = {}) {
  const onContinue = vi.fn().mockResolvedValue(undefined);
  const onOpen = vi.fn();

  render(
    <ContinueBanner
      conversationId={props.conversationId ?? "chat-a"}
      messageCount={props.messageCount ?? CONTINUE_AT}
      continuedTo={props.continuedTo ?? null}
      onContinue={props.onContinue ?? onContinue}
      onOpen={props.onOpen ?? onOpen}
    />,
  );

  return { onContinue, onOpen };
}

describe("ContinueBanner", () => {
  it("is hidden at 39 messages", () => {
    setup({ conversationId: "t-39", messageCount: 39 });

    expect(screen.queryByText("Continue in a new chat")).toBeNull();
  });

  it("is shown at 40 messages", () => {
    setup({ conversationId: "t-40", messageCount: 40 });

    expect(screen.getByText("Continue in a new chat")).toBeTruthy();
  });

  it("calls the API once and a second click while pending does nothing", async () => {
    let finish: () => void = () => {};
    const onContinue = vi.fn(() => new Promise<void>((resolve) => (finish = resolve)));
    setup({ conversationId: "t-pending", onContinue });

    const button = screen.getByText("Continue in a new chat");
    fireEvent.click(button);
    fireEvent.click(button);

    expect(onContinue).toHaveBeenCalledTimes(1);

    finish();
    await waitFor(() => expect(screen.getByText("Continue in a new chat")).toBeTruthy());
  });

  it("dismissing hides it for that chat only, and is not saved", () => {
    setup({ conversationId: "t-dismiss" });

    fireEvent.click(screen.getByText("Not now"));

    expect(screen.queryByText("Continue in a new chat")).toBeNull();

    cleanup();
    setup({ conversationId: "t-other" });

    expect(screen.getByText("Continue in a new chat")).toBeTruthy();
    expect(localStorage.length).toBe(0);
  });

  it("opens the chat that already continues this one, without calling the API", () => {
    const { onContinue, onOpen } = setup({ conversationId: "t-done", continuedTo: "chat-b" });

    fireEvent.click(screen.getByText("Open the continued chat"));

    expect(onOpen).toHaveBeenCalledWith("chat-b");
    expect(onContinue).not.toHaveBeenCalled();
  });

  it("shows an error and keeps the banner when it fails", async () => {
    const onContinue = vi.fn().mockRejectedValue(new Error("HTTP 503"));
    setup({ conversationId: "t-fail", onContinue });

    fireEvent.click(screen.getByText("Continue in a new chat"));

    await waitFor(() => expect(screen.getByRole("alert")).toBeTruthy());
    expect(screen.getByText("Continue in a new chat")).toBeTruthy();
  });
});
