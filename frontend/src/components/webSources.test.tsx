// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { ChatMessage, RetrievedMessage } from "../types";
import { MessageBubble } from "./MessageBubble";
import { safeLink } from "./webSources";

afterEach(cleanup);

const web = (url: string, site: string): RetrievedMessage => ({
  id: "web-" + site,
  payload: {
    url, filename: site, section_title: "Page about " + site, source_kind: "web",
    web_query: "capital of Peru", content: "Lima is the capital.",
  },
});

function show(content: string, context: RetrievedMessage[], onSearchWeb?: () => void) {
  const message: ChatMessage = {
    id: "a1", role: "assistant", content, createdAt: "2026-12-03T10:00:00Z", context,
  };
  return render(
    <MessageBubble message={message} onRetry={() => {}} onEdit={() => true}
      onRegenerate={() => {}} onSearchWeb={onSearchWeb} actionsDisabled={false} canRegenerate />,
  );
}

describe("web sources", () => {
  it("only makes links from web addresses", () => {
    expect(safeLink("https://a.com/x")).toBe("https://a.com/x");
    for (const bad of ["javascript:alert(1)", "data:text/html,x", "//a.com", "https://u:p@a.com/", "", undefined]) {
      expect(safeLink(bad)).toBeNull();
    }
  });

  it("lists the sources, cited ones first with their number, and what was searched", () => {
    show("Lima [C2].", [web("https://a.com/1", "a.com"), web("https://b.org/2", "b.org")]);
    const links = screen.getAllByRole("link");
    expect(links.map((l) => l.getAttribute("href"))).toEqual(["https://b.org/2", "https://a.com/1"]);
    expect(links[0].getAttribute("rel")).toBe("noopener noreferrer nofollow");
    expect(links[0].getAttribute("target")).toBe("_blank");
    expect(screen.getByRole("list", { name: "Web sources" }).textContent).toContain("Source 1");
    expect(screen.getByText(/Searched online for/).textContent).toContain("capital of Peru");
  });

  it("never links an unsafe address", () => {
    show("x", [web("javascript:alert(1)", "evil.com")]);
    expect(screen.queryByRole("link")).toBeNull();
  });

  it("offers a web search only for an answer without web sources", () => {
    const search = vi.fn();
    show("x", [], search);
    fireEvent.click(screen.getByRole("button", { name: "Search the web" }));
    expect(search).toHaveBeenCalledWith("a1");
    cleanup();
    show("x", [web("https://a.com/1", "a.com")], search);
    expect(screen.queryByRole("button", { name: "Search the web" })).toBeNull();
  });
});
