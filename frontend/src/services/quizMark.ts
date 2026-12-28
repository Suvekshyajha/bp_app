// Marks the typed word of a fill-in-the-blank question, in the browser and without a model.

// Letters, marks and digits only: case, spaces and punctuation do not count
const letters = (text: string) => [...text.normalize("NFKC").toLowerCase().replace(/[^\p{L}\p{M}\p{N}]/gu, "")];

// How many letters were left out, added, changed or swapped with their neighbour
function slips(a: string[], b: string[]): number {
  const rows = Array.from({ length: a.length + 1 }, (_, i) => Array.from({ length: b.length + 1 }, (_, j) => i || j));
  for (let j = 0; j <= b.length; j++) rows[0][j] = j;

  for (let i = 1; i <= a.length; i++) {
    for (let j = 1; j <= b.length; j++) {
      const same = a[i - 1] === b[j - 1] ? 0 : 1;
      rows[i][j] = Math.min(rows[i - 1][j] + 1, rows[i][j - 1] + 1, rows[i - 1][j - 1] + same);
      if (i > 1 && j > 1 && a[i - 1] === b[j - 2] && a[i - 2] === b[j - 1]) {
        rows[i][j] = Math.min(rows[i][j], rows[i - 2][j - 2] + 1);
      }
    }
  }

  return rows[a.length][b.length];
}

const digits = (word: string[]) => word.filter((ch) => /\p{N}/u.test(ch)).join("");

// "slip" is right with a small spelling mistake: one in a word of 5 letters or more, two from 10 on
export function markWord(typed: string, answer: string): "right" | "slip" | "wrong" {
  const [a, b] = [letters(typed), letters(answer)];
  if (a.length === 0) return "wrong";
  if (a.join("") === b.join("")) return "right";
  // Too long to be a slip: no need to compare
  if (Math.abs(a.length - b.length) > 2 || digits(a) !== digits(b)) return "wrong";
  const allowed = b.length >= 10 ? 2 : b.length >= 5 ? 1 : 0;
  return slips(a, b) <= allowed ? "slip" : "wrong";
}
