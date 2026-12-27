import { readFileSync } from "node:fs";
import path from "node:path";

import { fileSize, fitted, MAX_FILE_BYTES, prepareReceipt, sniff } from "./receiptImage";

// Read, not imported: the image build has only frontend/ and still type-checks this file.
const sizes = JSON.parse(readFileSync(path.resolve(process.cwd(), "../backend/tests/fixtures/070_receipt_sizes.json"), "utf8")) as [number, number, number, number][];

const bytes = (...parts: (string | number[])[]) => new Uint8Array(parts.flatMap((p) => (typeof p === "string" ? [...p].map((c) => c.charCodeAt(0)) : p)));
const JPEG = bytes([0xff, 0xd8, 0xff, 0xe0], "____JFIF____");
const PDF = bytes("%PDF-1.7\n%%EOF\n");
const HEIC = bytes([0, 0, 0, 24], "ftypheic____");
/** jsdom's File has no arrayBuffer on slices in every version; this one has what the code reads. */
const file = (b: Uint8Array, size = b.length) => ({ size, slice: () => ({ arrayBuffer: async () => b.buffer }) }) as unknown as Blob;
const small = { size: 10 } as Blob;

test.each(sizes)("%i x %i becomes %i x %i, as on the server", (w, h, nw, nh) => {
  expect(fitted(w, h)).toEqual([nw, nh]);
});

test("files are told apart by their first bytes", () => {
  expect(sniff(JPEG)).toBe("photo");
  expect(sniff(bytes([0x89], "PNG\r\n", [0x1a], "\n____"))).toBe("photo");
  expect(sniff(bytes("RIFF____WEBPVP8 "))).toBe("photo");
  expect(sniff(bytes("RIFF____WAVEfmt "))).toBeNull();
  expect(sniff(PDF)).toBe("pdf");
  expect(sniff(HEIC)).toBe("heic");
  expect(sniff(bytes("<svg xmlns=...>"))).toBeNull();
  expect(sniff(bytes("GIF89a"))).toBeNull();
  expect(sniff(new Uint8Array())).toBeNull();
});

test("a photo is drawn again, a PDF goes as it is", async () => {
  const draw = vi.fn(async () => small);
  expect(await prepareReceipt(file(JPEG), draw)).toEqual({ kind: "photo", blob: small });
  const pdf = file(PDF);
  expect(await prepareReceipt(pdf, draw)).toEqual({ kind: "pdf", blob: pdf });
  expect(draw).toHaveBeenCalledTimes(1);
});

test("a file that cannot be added says why", async () => {
  const broken = async () => {
    throw new Error("decode");
  };
  await expect(prepareReceipt(file(bytes("hello")))).rejects.toThrow("Only photos (JPEG, PNG, WebP) and PDF files can be added.");
  await expect(prepareReceipt(file(JPEG), broken)).rejects.toThrow("This picture cannot be read.");
  await expect(prepareReceipt(file(HEIC), broken)).rejects.toThrow("iPhone photos (HEIC)");
  expect((await prepareReceipt(file(HEIC), async () => small)).kind).toBe("photo"); // Safari can
});

test("the limit counts the file that is sent: the PDF, or the photo after it was made smaller", async () => {
  expect(MAX_FILE_BYTES).toBe(10 * 1024 * 1024);
  await expect(prepareReceipt(file(PDF, MAX_FILE_BYTES + 1))).rejects.toThrow("larger than 10 MB");
  expect((await prepareReceipt(file(PDF, MAX_FILE_BYTES))).kind).toBe("pdf");
  expect((await prepareReceipt(file(JPEG, 40_000_000), async () => small)).kind).toBe("photo");
});

test("sizes read like sizes", () => {
  expect([0, 40_000, 420_000, 9_960_000, 96_300_000, 1_240_000_000].map(fileSize)).toEqual(["0.1 MB", "0.1 MB", "0.4 MB", "10.0 MB", "96 MB", "1.2 GB"]);
});
