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

  it("let the page talk to its own backend and to nobody else", () => {
    const [name, self, api, socket, ...more] = directive("connect-src")!.split(" ");

    expect([name, self, more]).toEqual(["connect-src", "'self'", []]);
    expect(api).toMatch(/^https:\/\/[a-z0-9.-]+$/);
    expect(socket).toBe(api.replace("https:", "wss:"));
  });

  it("still allow pictures made in the page", () => {
    expect(directive("img-src")).toContain("blob:");
  });
});
