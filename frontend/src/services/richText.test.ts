// @vitest-environment jsdom
import { describe, expect, it } from "vitest";
import { plainText, readMarkdown, writeMarkdown } from "./richText";

const box = (html = "") => {
  const element = document.createElement("div");
  element.innerHTML = html;
  return element;
};
const shown = (markdown: string) => {
  const element = box();
  writeMarkdown(element, markdown);
  return element.innerHTML;
};

describe("showing a saved entry", () => {
  it("shows bold, italic and bullets, not their marks", () => {
    expect(shown("a **big** day")).toBe("<div>a <b>big</b> day</div>");
    expect(shown("*soft*")).toBe("<div><i>soft</i></div>");
    expect(shown("***both***")).toBe("<div><b><i>both</i></b></div>");
    expect(shown("- one\n- two\nafter")).toBe("<ul><li>one</li><li>two</li></ul><div>after</div>");
  });

  it("leaves asterisks that are not formatting alone", () => {
    expect(shown("2 * 3 * 4 and a lone **")).toBe("<div>2 * 3 * 4 and a lone **</div>");
  });

  it("never turns text into markup", () => {
    const element = box();
    writeMarkdown(element, "<img src=x onerror=alert(1)> **<script>x</script>**");

    expect(element.querySelector("img, script")).toBeNull();
    expect(element.textContent).toContain("<script>x</script>");
  });
});

describe("reading what was written", () => {
  it.each([
    ["<div>a <b>big</b> day</div>", "a **big** day"],
    ["plain<div><strong>bold</strong></div><div><br></div><div><em>it</em></div>", "plain\n**bold**\n\n*it*"],
    ["<ul><li>one</li><li><b>two</b></li></ul><div>after</div>", "- one\n- **two**\nafter"],
    ["<div><b>big </b>day</div>", "**big** day"],
    ["<div><b>bi</b><b>g</b></div>", "**big**"],
    ['<div><span style="font-weight: bold">css</span></div>', "**css**"],
    ["<div>a&nbsp;b<br></div>", "a b"],
    ["<ul><li><br></li></ul>", ""],
    ["<div><br></div>", ""],
  ])("%s", (html, markdown) => {
    expect(readMarkdown(box(html))).toBe(markdown);
  });

  it.each([
    "a **big** day", "- one\n- **two** *three*", "**a*b***", "**a***b*", "line\n\nafter a gap", "***x*** y",
  ])("keeps %j through showing and reading", (markdown) => {
    const element = box();
    writeMarkdown(element, markdown);

    expect(readMarkdown(element)).toBe(markdown);
  });

  it("gives a preview without marks", () => {
    expect(plainText("**Big** day\n- *one* more")).toBe("Big day one more");
  });
});
