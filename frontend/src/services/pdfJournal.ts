// The journal as a PDF file, written in the browser (the library is loaded only when it is asked for).
//
// The standard PDF fonts draw Latin letters only. Emoji are drawn as small pictures made by the
// browser's own emoji font and placed in the line like letters. Any other script (Nepali, say)
// cannot be drawn this way, so canDrawInPdf says no and the page prints through the browser instead.

import type { JournalEntry } from "../types";
import { moodFor } from "./journalStats";
import { readableDate } from "./journalText";

export type EmojiPicture = (emoji: string) => string | null;

// Latin letters and the common punctuation of the standard PDF fonts
const PDF_LETTERS = /^[\t\n\r\u0020-\u007E\u00A0-\u00FF\u2013\u2014\u2018\u2019\u201C\u201D\u2022\u2026\u20AC]*$/;
// One emoji: a flag, a keycap, or a picture with its skin tone, variation and joined parts
const SHADE = "[\\u{1F3FB}-\\u{1F3FF}]";
const PICTURE = `\\p{Extended_Pictographic}(?:\\uFE0F|${SHADE})?`;
const EMOJI = new RegExp(`\\p{Regional_Indicator}{2}|[#*0-9]\\uFE0F?\\u20E3|${PICTURE}(?:\\u200D${PICTURE})*`, "gu");
const INVISIBLE = /[️‍]/g;
const PICTURE_SIZE = 96;
const pictures = new Map<string, string | null>();

// The browser's own picture of an emoji (a PNG data URL), or null when it cannot make one
export const browserEmoji: EmojiPicture = (emoji) => {
  if (pictures.has(emoji)) return pictures.get(emoji) ?? null;

  let url: string | null = null;

  try {
    const canvas = document.createElement("canvas");
    canvas.width = canvas.height = PICTURE_SIZE;
    const context = canvas.getContext("2d", { willReadFrequently: true });

    if (context) {
      context.font = `72px "Apple Color Emoji","Segoe UI Emoji","Noto Color Emoji",sans-serif`;
      context.fillText(emoji, 4, 76);
      const pixels = context.getImageData(0, 0, PICTURE_SIZE, PICTURE_SIZE).data;

      // A font without that emoji leaves the picture empty: that is no picture
      for (let at = 3; at < pixels.length; at += 4) {
        if (pixels[at] > 0) {
          url = canvas.toDataURL("image/png");
          break;
        }
      }
    }
  } catch {
    url = null;
  }

  pictures.set(emoji, url);

  return url;
};

interface Piece { text: string; emoji: boolean }

// The text cut into letters and emoji. A mark that the standard fonts draw (©) stays a letter.
function piecesOf(text: string): Piece[] {
  const found: Piece[] = [];
  let last = 0;

  for (const match of text.matchAll(EMOJI)) {
    const at = match.index ?? 0;
    const token = match[0];

    if (at > last) found.push({ text: text.slice(last, at), emoji: false });
    found.push({ text: token, emoji: !PDF_LETTERS.test(token.replace(INVISIBLE, "")) });
    last = at + token.length;
  }

  if (last < text.length) found.push({ text: text.slice(last), emoji: false });

  return found;
}

export function canDrawInPdf(entries: JournalEntry[], picture: EmojiPicture = browserEmoji): boolean {
  const checked = new Set<string>();

  for (const entry of entries) {
    for (const piece of piecesOf(`${entry.title}\n${entry.content}\n${(entry.tags ?? []).join(" ")}`)) {
      if (piece.emoji) {
        if (!checked.has(piece.text) && !picture(piece.text)) return false;
        checked.add(piece.text);
      } else if (!PDF_LETTERS.test(piece.text.replace(INVISIBLE, ""))) {
        return false;
      }
    }
  }

  return true;
}

type Atom = { kind: "text"; text: string } | { kind: "emoji"; emoji: string; image: string };

const oldestFirst = (entries: JournalEntry[]) => [...entries].sort((a, b) => a.entryDate.localeCompare(b.entryDate));

export async function toPdf(entries: JournalEntry[], exportedOn: string, picture: EmojiPicture = browserEmoji): Promise<Uint8Array> {
  const { jsPDF } = await import("jspdf");
  const doc = new jsPDF({ unit: "pt", format: "a4" });
  const margin = 48;
  const width = doc.internal.pageSize.getWidth() - margin * 2;
  const bottom = doc.internal.pageSize.getHeight() - margin;
  let y = margin;

  const write = (text: string, size: number, options: { bold?: boolean; grey?: boolean; after?: number } = {}) => {
    doc.setFont("helvetica", options.bold ? "bold" : "normal");
    doc.setFontSize(size);
    doc.setTextColor(options.grey ? 110 : 17);
    const lineHeight = size * 1.4;
    const emojiWidth = size * 1.15;
    const widthOf = (atom: Atom) => (atom.kind === "text" ? doc.getTextWidth(atom.text) : emojiWidth);

    const atomsOf = (word: string): Atom[] =>
      piecesOf(word).flatMap((piece): Atom[] => {
        const image = piece.emoji ? picture(piece.text) : null;

        return image ? [{ kind: "emoji", emoji: piece.text, image }] : [{ kind: "text", text: piece.text.replace(INVISIBLE, "") }];
      });

    const lines: Atom[][] = [];
    let line: Atom[] = [];
    let used = 0;

    const add = (atoms: Atom[]) => {
      for (const atom of atoms) {
        const last = line[line.length - 1];

        if (atom.kind === "text" && last?.kind === "text") last.text += atom.text;
        else line.push({ ...atom });
      }
      used += atoms.reduce((sum, atom) => sum + widthOf(atom), 0);
    };

    const newLine = () => {
      const last = line[line.length - 1];

      if (last?.kind === "text") last.text = last.text.trimEnd();
      lines.push(line);
      line = [];
      used = 0;
    };

    for (const paragraph of text.replace(/\r\n?/g, "\n").replace(/\t/g, "    ").split("\n")) {
      for (const token of paragraph.split(/( +)/)) {
        if (!token) continue;

        if (token.startsWith(" ")) {
          if (line.length) add([{ kind: "text", text: token }]); // no spaces at the start of a line
          continue;
        }

        let atoms = atomsOf(token);
        const size_ = atoms.reduce((sum, atom) => sum + widthOf(atom), 0);

        if (used + size_ > width && line.length) newLine();

        // A word wider than a line (an address, say) is broken wherever it reaches the edge
        if (size_ > width) {
          atoms = atoms.flatMap((atom): Atom[] => (atom.kind === "text" ? Array.from(atom.text, (char) => ({ kind: "text", text: char })) : [atom]));

          for (const atom of atoms) {
            if (used + widthOf(atom) > width && line.length) newLine();
            add([atom]);
          }
          continue;
        }

        add(atoms);
      }

      newLine();
    }

    for (const atoms of lines) {
      if (y + lineHeight > bottom) {
        doc.addPage();
        y = margin;
      }

      let x = margin;

      for (const atom of atoms) {
        if (atom.kind === "text") {
          if (atom.text) doc.text(atom.text, x, y + size);
        } else {
          const box = size * 1.1;
          doc.addImage(atom.image, "PNG", x, y + size * 0.95 - box, box, box, atom.emoji);
        }
        x += widthOf(atom);
      }

      y += lineHeight;
    }

    y += options.after ?? 4;
  };

  write("Journal", 22, { bold: true, after: 2 });
  write(`Exported ${exportedOn}`, 10, { grey: true, after: 18 });

  for (const entry of oldestFirst(entries)) {
    const mood = moodFor(entry.mood);
    const extra = [
      ...(mood ? [`Mood: ${mood.label}`] : []),
      ...(entry.tags?.length ? ["Tags: " + entry.tags.map((tag) => "#" + tag).join(" ")] : []),
    ].join(" - ");

    write(entry.title.trim() || "Untitled", 15, { bold: true, after: 2 });
    write(readableDate(entry.entryDate), 10, { grey: true, after: extra ? 1 : 6 });
    if (extra) write(extra, 10, { grey: true, after: 6 });
    write(entry.content.trim(), 11, { after: 20 });
  }

  return new Uint8Array(doc.output("arraybuffer"));
}
