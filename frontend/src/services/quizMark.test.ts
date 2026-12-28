import { describe, expect, it } from "vitest";
import { markWord } from "./quizMark";

describe("markWord", () => {
  it.each([
    ["Chlorophyll", "chlorophyll", "right"], ["  carbon   dioxide. ", "Carbon dioxide", "right"], ["co-factor", "cofactor", "right"],
    ["प्रकाश", "प्रकाश", "right"],
    ["clorophyll", "chlorophyll", "slip"], ["chlorohpyll", "chlorophyll", "slip"], ["chloroplast", "chloroplasts", "slip"],
    ["carbon dioxid", "carbon dioxide", "slip"],
    ["meiosis", "mitosis", "wrong"], ["neuron", "neutron", "wrong"], ["", "mitosis", "wrong"], ["?!", "mitosis", "wrong"],
    ["photosystem 1", "photosystem 2", "wrong"], ["x".repeat(5000), "mitosis", "wrong"],
  ])("reads %s for %s as %s", (typed, answer, result) => {
    expect(markWord(typed, answer)).toBe(result);
  });

  it.each([
    ["hypotonic", "hypertonic"], ["hypothermia", "hyperthermia"], ["exothermic", "endothermic"], ["efferent", "afferent"],
    ["adsorption", "absorption"], ["intracellular", "intercellular"], ["saturated", "unsaturated"], ["symmetric", "asymmetric"],
    ["reversible", "irreversible"], ["photosystem I", "photosystem II"], ["World War I", "World War II"], ["nitrate ion", "nitrite ion"],
    ["प्रवेश", "प्रदेश"],
  ])("never takes %s for %s", (one, other) => {
    expect([markWord(one, other), markWord(other, one)]).toEqual(["wrong", "wrong"]);
  });
});
