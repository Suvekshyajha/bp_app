// Marks the typed word of a fill-in-the-blank question, in the browser and without a model.

// Letters, marks and digits only: case, spaces and punctuation do not count
const letters = (text: string) => text.normalize("NFKC").toLowerCase().replace(/[^\p{L}\p{M}\p{N}]/gu, "");
const shortWords = (text: string) =>
  text.split(/[\s-]+/).map(letters).filter((word) => word.length > 0 && word.length <= 3).join(" ");

const LEAST = 8; // letters: in shorter words one letter often makes another word (neuron, neutron)

// One letter left out, added, or swapped with its neighbour, and never the first one. A changed letter is no slip:
// nitrate and nitrite, adsorption and absorption, symmetric and asymmetric are different things.
function oneSlip(a: string, b: string): boolean {
  const [long, short] = a.length >= b.length ? [a, b] : [b, a];
  let at = 0;
  while (at < short.length && long[at] === short[at]) at++;
  if (at === 0) return false;
  if (long.length === short.length + 1) return long.slice(at + 1) === short.slice(at);
  return (
    long.length === short.length && long[at] === short[at + 1] && long[at + 1] === short[at] &&
    long.slice(at + 2) === short.slice(at + 2)
  );
}

// "slip" is right with one small typing mistake. English letters only: elsewhere one sign often makes another word.
export function markWord(typed: string, answer: string): "right" | "slip" | "wrong" {
  const [a, b] = [letters(typed), letters(answer)];
  if (!a) return "wrong";
  if (a === b) return "right";
  if (b.length < LEAST || !/^[a-z]+$/.test(a + b) || shortWords(typed) !== shortWords(answer)) return "wrong";
  return oneSlip(a, b) ? "slip" : "wrong";
}
