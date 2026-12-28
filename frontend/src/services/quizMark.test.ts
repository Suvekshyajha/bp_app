import { describe, expect, it } from "vitest";
import { markWord } from "./quizMark";

describe("markWord", () => {
  it.each([
    ["Chlorophyll", "chlorophyll", "right"], ["  carbon   dioxide. ", "Carbon dioxide", "right"], ["co-factor", "cofactor", "right"],
    ["clorophyl", "chlorophyll", "slip"], ["mitosos", "mitosis", "slip"], ["mitsois", "mitosis", "slip"], ["प्रकाश", "प्रकाश", "right"],
    ["meiosis", "mitosis", "wrong"], ["cat", "car", "wrong"], ["", "mitosis", "wrong"], ["?!", "mitosis", "wrong"],
    ["photosystem 1", "photosystem 2", "wrong"], ["x".repeat(5000), "mitosis", "wrong"],
  ])("reads %s for %s as %s", (typed, answer, result) => {
    expect(markWord(typed, answer)).toBe(result);
  });
});
