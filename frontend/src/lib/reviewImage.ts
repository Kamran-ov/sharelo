import type { ReviewModel } from "./yearReview";
import { tokenValue } from "./tokens";

// Text goes on the canvas through `fillText` only: the hidden-amounts test (065 KEY) reads every
// string drawn there, and guard/review-image.test.ts keeps other ways of drawing text out.
const WIDTH = 720;
const PAD = 40;
const SCALE = 2;
const INNER = WIDTH - 2 * PAD;
const COLUMN_HEIGHT = 120;

const FILLS = ["--person-1", "--person-2", "--person-3", "--person-4", "--person-5", "--person-6", "--person-7", "--person-8"];

function wrap(ctx: CanvasRenderingContext2D, text: string, max: number): string[] {
  const out: string[] = [];
  let line = "";
  for (const word of text.split(" ")) {
    const next = line === "" ? word : `${line} ${word}`;
    if (line !== "" && ctx.measureText(next).width > max) {
      out.push(line);
      line = word;
    } else line = next;
  }
  return line === "" ? out : [...out, line];
}

/** Cut with "…" where one line has to do (a row's label). */
function fit(ctx: CanvasRenderingContext2D, text: string, max: number): string {
  if (ctx.measureText(text).width <= max) return text;
  let cut = text.length - 1;
  while (cut > 1 && ctx.measureText(`${text.slice(0, cut)}…`).width > max) cut -= 1;
  return `${text.slice(0, cut)}…`;
}

/** Lays the model out and returns the height; draws only when `draw` is set, so one function
 *  decides both the size and the picture. */
function paint(ctx: CanvasRenderingContext2D, model: ReviewModel, draw: boolean): number {
  const [body, heading] = [tokenValue("--font-body"), tokenValue("--font-heading")];
  const ink = tokenValue("--text");
  const muted = tokenValue("--text-muted");
  let y = PAD;
  const put = (text: string, x: number, at: number, color: string) => {
    if (!draw) return;
    ctx.fillStyle = color;
    ctx.fillText(text, x, at);
  };
  const box = (x: number, at: number, w: number, h: number, token: string) => {
    if (!draw || w <= 0 || h <= 0) return;
    ctx.fillStyle = tokenValue(token);
    ctx.fillRect(x, at, w, h);
  };
  const paragraph = (text: string, font: string, line: number, color: string) => {
    if (text === "") return;
    ctx.font = font;
    for (const part of wrap(ctx, text, INNER)) {
      put(part, PAD, y, color);
      y += line;
    }
  };

  paragraph(model.title, `600 28px ${heading}`, 36, ink);
  if (model.until) paragraph(model.until, `16px ${body}`, 24, muted);
  y += 6;
  paragraph(model.headline, `18px ${body}`, 26, ink);
  paragraph(model.compare, `18px ${body}`, 26, ink);

  for (const section of model.sections) {
    y += 20;
    box(PAD, y, INNER, 1, "--border");
    y += 18;
    paragraph(section.title, `600 20px ${heading}`, 28, ink);
    paragraph(section.sentence, `16px ${body}`, 24, muted);
    y += 6;
    if (section.kind === "columns") {
      const step = INNER / section.rows.length;
      ctx.font = `12px ${body}`;
      section.rows.forEach((row, i) => {
        const height = Math.round(row.ratio * COLUMN_HEIGHT);
        const x = PAD + i * step;
        put(row.short ?? row.value, x + 2, y + COLUMN_HEIGHT - height, muted);
        box(x + 2, y + 16 + COLUMN_HEIGHT - height, step - 6, height, row.mark ? "--brand-primary" : "--brand-highlight");
        put(row.label.slice(0, 3), x + 2, y + COLUMN_HEIGHT + 22, muted);
      });
      y += COLUMN_HEIGHT + 42;
      continue;
    }
    for (const row of section.rows) {
      ctx.font = `600 16px ${body}`;
      const width = ctx.measureText(row.value).width;
      put(row.value, WIDTH - PAD - width, y, ink);
      ctx.font = `16px ${body}`;
      put(fit(ctx, row.label, INNER - width - 16), PAD, y, ink);
      y += 22;
      box(PAD, y, INNER, 8, "--border-subtle");
      box(PAD, y, row.ratio * INNER, 8, row.slot ? FILLS[(row.slot - 1) % FILLS.length] : "--brand-primary");
      y += 13;
      if (row.note) {
        ctx.font = `13px ${body}`;
        put(fit(ctx, row.note, INNER), PAD, y, muted);
        y += 18;
      }
      y += 7;
    }
  }
  return y + PAD - 10;
}

/** The review as a PNG in the token colours of the viewer's current mode. */
export function renderReviewPng(model: ReviewModel): Promise<Blob> {
  const canvas = document.createElement("canvas");
  const ctx = canvas.getContext("2d");
  if (!ctx) return Promise.reject(new Error("no canvas"));
  const height = paint(ctx, model, false);
  canvas.width = WIDTH * SCALE;
  canvas.height = height * SCALE; // setting the size also resets the context
  ctx.scale(SCALE, SCALE);
  ctx.textBaseline = "top";
  ctx.fillStyle = tokenValue("--surface-card");
  ctx.fillRect(0, 0, WIDTH, height);
  paint(ctx, model, true);
  return new Promise((resolve, reject) => canvas.toBlob((b) => (b ? resolve(b) : reject(new Error("no png"))), "image/png"));
}
