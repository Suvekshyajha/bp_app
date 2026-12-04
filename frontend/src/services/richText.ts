// The journal editor shows real bold, italic and bullets, but an entry is
// stored as plain text with **bold**, *italic* and "- " lines, so search,
// previews and entries made from chat all read the same thing. Elements are
// built one by one and text is only ever set as text: nothing an entry holds
// can become markup.

interface Run {
  text: string;
  bold: boolean;
  italic: boolean;
}

interface Line {
  bullet: boolean;
  runs: Run[];
}

const BULLET = /^[-*] /;
const space = (value: string | undefined) => value === undefined || /\s/.test(value);

// A run of asterisks is formatting only when it has a partner: it opens
// before a non-space and closes after one
function parseLine(line: string): Run[] {
  const parts = line.split(/(\*+)/);
  const marks = new Map<number, { bold: boolean; italic: boolean }>();
  const open: { bold: number | null; italic: number | null } = { bold: null, italic: null };

  parts.forEach((part, index) => {
    if (index % 2 === 0 || part.length > 3) return;

    const canOpen = !space(parts[index + 1]?.[0]);
    const canClose = !space(parts[index - 1]?.slice(-1) || parts[index - 2]?.slice(-1));

    for (const [style, wanted] of [["bold", part.length >= 2], ["italic", part.length !== 2]] as const) {
      if (!wanted) continue;
      const from = open[style];

      if (from !== null && canClose) {
        for (const at of [from, index]) {
          const found = marks.get(at) ?? { bold: false, italic: false };
          marks.set(at, { ...found, [style]: true });
        }
        open[style] = null;
      } else if (canOpen) {
        open[style] = index;
      }
    }
  });

  const runs: Run[] = [];
  let bold = false;
  let italic = false;

  parts.forEach((part, index) => {
    const mark = marks.get(index);
    let text = part;

    if (mark) {
      if (mark.bold) bold = !bold;
      if (mark.italic) italic = !italic;
      text = part.slice((mark.bold ? 2 : 0) + (mark.italic ? 1 : 0)); // unpaired stars stay
    }

    if (text) runs.push({ text, bold, italic });
  });

  return runs;
}

function filled(parent: HTMLElement, runs: Run[]): HTMLElement {
  for (const run of runs) {
    let node: Node = document.createTextNode(run.text);

    for (const [on, tag] of [[run.italic, "i"], [run.bold, "b"]] as const) {
      if (!on) continue;
      const wrapper = document.createElement(tag);
      wrapper.append(node);
      node = wrapper;
    }

    parent.append(node);
  }

  if (!runs.length) parent.append(document.createElement("br"));
  return parent;
}

export function writeMarkdown(element: HTMLElement, markdown: string): void {
  element.replaceChildren();
  if (!markdown) return;

  let list: HTMLElement | null = null;

  for (const line of markdown.split("\n")) {
    if (BULLET.test(line)) {
      if (!list) element.append((list = document.createElement("ul")));
      list.append(filled(document.createElement("li"), parseLine(line.slice(2))));
    } else {
      list = null;
      element.append(filled(document.createElement("div"), parseLine(line)));
    }
  }
}

const BLOCKS = ["DIV", "P", "UL", "OL", "LI"];

function readLines(root: HTMLElement): Line[] {
  const lines: Line[] = [];
  let line: Line | null = null;
  const close = () => {
    if (line) lines.push(line);
    line = null;
  };

  const walk = (node: Node, bold: boolean, italic: boolean, bullet: boolean) => {
    if (node.nodeType === Node.TEXT_NODE) {
      (node.textContent ?? "").replace(/\u00a0/g, " ").split("\n").forEach((text, index) => {
        if (index) close();
        line ??= { bullet, runs: [] };
        if (text) line.runs.push({ text, bold, italic });
      });
      return;
    }

    if (!(node instanceof HTMLElement)) return;

    if (node.tagName === "BR") {
      line ??= { bullet, runs: [] };
      if (node.nextSibling) {
        close();
        line = { bullet, runs: [] };
      }
      return;
    }

    const weight = node.style.fontWeight;
    const slant = node.style.fontStyle;
    const isBold = weight ? weight === "bold" || Number(weight) >= 600 : bold || /^(B|STRONG)$/.test(node.tagName);
    const isItalic = slant ? slant === "italic" : italic || /^(I|EM)$/.test(node.tagName);
    const block = BLOCKS.includes(node.tagName);
    const item = bullet || node.tagName === "LI";

    if (block) close();
    if (block && !node.firstChild) lines.push({ bullet: item, runs: [] });
    node.childNodes.forEach((child) => walk(child, isBold, isItalic, item));
    if (block) close();
  };

  root.childNodes.forEach((child) => walk(child, false, false, false));
  close();
  return lines;
}

function lineText(runs: Run[]): string {
  // Spaces keep a style only between two words that have it, so a mark never
  // sits against a space (it would not be read back as a mark)
  const pieces = runs.flatMap((run) =>
    run.text.split(/(\s+)/).filter(Boolean).map((text) => ({ ...run, text })),
  );
  pieces.forEach((piece, index) => {
    if (!/^\s+$/.test(piece.text)) return;
    const before = pieces[index - 1];
    const after = pieces[index + 1];
    piece.bold = !!(before?.bold && after?.bold);
    piece.italic = !!(before?.italic && after?.italic);
  });

  let text = "";
  let bold = false;
  let italic = false;

  for (const piece of [...pieces, { text: "", bold: false, italic: false }]) {
    if (piece.bold !== bold) text += "**";
    if (piece.italic !== italic) text += "*";
    ({ bold, italic } = piece);
    text += piece.text;
  }

  return text;
}

export function readMarkdown(element: HTMLElement): string {
  const lines = readLines(element);
  if (!lines.some((line) => line.runs.some((run) => run.text.trim()))) return "";

  return lines.map((line) => (line.bullet ? "- " : "") + lineText(line.runs)).join("\n");
}

export function plainText(markdown: string): string {
  return markdown
    .split("\n")
    .map((line) => parseLine(line.replace(BULLET, "")).map((run) => run.text).join(""))
    .join(" ")
    .replace(/\s+/g, " ")
    .trim();
}
