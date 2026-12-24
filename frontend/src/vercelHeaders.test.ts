import { describe, expect, it } from "vitest";
import own from "../vercel.json";
import root from "../../vercel.json";

const policy = (config: typeof own) =>
  config.headers[0].headers.find((header) => header.key === "Content-Security-Policy")!.value;

const directive = (name: string) =>
  policy(own).split(";").map((part) => part.trim()).find((part) => part.startsWith(name + " "));

describe("the website's security headers", () => {
  it("are the same whichever folder Vercel builds from", () => {
    expect(root.headers).toEqual(own.headers);
  });

  it("only run the site's own scripts", () => {
    expect(directive("script-src")).toBe("script-src 'self'");
    expect(directive("default-src")).toBe("default-src 'self'");
  });

  it("still allow what the app uses: the API, the chat connection and pictures made in the page", () => {
    expect(directive("connect-src")).toBe("connect-src 'self' https: wss:");
    expect(directive("img-src")).toContain("blob:");
  });
});
