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
    fireEvent.click(screen.getByRole("button", { name: "+ 1 more source" }));
    const links = screen.getAllByRole("link");
    expect(links.map((l) => l.getAttribute("href"))).toEqual(["https://b.org/2", "https://a.com/1"]);
    expect(links[0].getAttribute("rel")).toBe("noopener noreferrer nofollow");
    expect(links[0].getAttribute("target")).toBe("_blank");
    expect(screen.getByRole("list", { name: "Web sources" }).textContent).toContain("Source 1");
    expect(screen.getByTitle("Searched online for: capital of Peru")).toBeTruthy();
    expect(screen.getByText("2 results")).toBeTruthy();
  });

  it("shows two cited sources and keeps the rest behind a control", () => {
    const sites = ["a.com", "b.org", "c.net", "d.io"];
    show("One [C1]. Two [C2]. Three [C3].", sites.map((s) => web(`https://www.${s}/x`, s)));
    const rows = () => screen.getByRole("list", { name: "Web sources" }).querySelectorAll("li");
    expect(rows().length).toBe(2);
    expect(rows()[0].querySelector(".web-site")?.textContent).toBe("a.com");
    const more = screen.getByRole("button", { name: "+ 2 more sources" });
    expect(more.getAttribute("aria-expanded")).toBe("false");
    fireEvent.click(more);
    expect(rows().length).toBe(4);
    expect(rows()[3].textContent).toContain("Also found");
    fireEvent.click(screen.getByRole("button", { name: "Show fewer sources" }));
    expect(rows().length).toBe(2);
  });

  it("offers the sources even when the answer cites none", () => {
    show("x", [web("https://a.com/1", "a.com")]);
    expect(screen.queryByRole("link")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Show 1 source" }));
    expect(screen.getAllByRole("link").length).toBe(1);
  });

  it("marks a web citation with its number only, and still opens it", () => {
    show("Lima [C1].", [web("https://a.com/1", "a.com")]);
    const marker = screen.getByRole("button", { name: "Source 1" });
    expect(marker.textContent).toBe("1");
    fireEvent.click(marker);
    expect(screen.getByRole("link", { name: "Open page" }).getAttribute("href")).toBe("https://a.com/1");
  });

  it("never links an unsafe address", () => {
    show("x [C1]", [web("javascript:alert(1)", "evil.com")]);
    expect(screen.queryByRole("link")).toBeNull();
  });

  it("gives the marker in the answer the same number as the row in the list", () => {
    // The answer cites the second excerpt first, so it is "1" for the reader in both places
    show("Lima [C2]. Cusco [C1].", [web("https://a.com/1", "a.com"), web("https://b.org/2", "b.org")]);
    const first = screen.getAllByRole("button", { name: /^Source \d$/ })[0];
    expect(first.textContent).toBe("1");
    fireEvent.click(first);
    expect(screen.getByRole("link", { name: "Open page" }).getAttribute("href")).toBe("https://b.org/2");
    const row = screen.getByRole("list", { name: "Web sources" }).querySelector("li");
    expect(row?.textContent).toContain("Source 1");
    expect(row?.textContent).toContain("b.org");
  });

  it("shows no marker for a citation that points at no excerpt", () => {
    show("Lima [C5].", [web("https://a.com/1", "a.com"), web("https://b.org/2", "b.org")]);
    expect(screen.queryByRole("button", { name: /^Source \d/ })).toBeNull();
    expect(screen.queryByText("5")).toBeNull();
  });

  it("never links an address that carries a password", () => {
    show("x [C1]", [web("https://user:pw@evil.com/x", "evil.com")]);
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
