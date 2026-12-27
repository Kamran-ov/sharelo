// Ticket 072: the address of an exported file and what the form offers. The query comes from the
// page as the page itself asked for its data; nothing here reads a filter again.

export type FileKind = "xlsx" | "csv";
export type Separator = "comma" | "semicolon";
export type ExportChoice = { file: FileKind; separator: Separator; payments: boolean };

/** What the page shows: its API route and the query it was read with. */
export type ExportSource = { route: string; query: string };

/** An Excel in a language with decimal commas splits a CSV at semicolons. */
export function defaultSeparator(language: string): Separator {
  try {
    return new Intl.NumberFormat(language).format(1.5).includes(",") ? "semicolon" : "comma";
  } catch {
    return "comma"; // not a language tag
  }
}

/** `/groups/1/expenses/` + `category=3` → `/groups/1/expenses/export/?category=3&file=xlsx`. */
export function exportPath({ route, query }: ExportSource, choice: ExportChoice): string {
  const params = new URLSearchParams(query);
  params.set("file", choice.file);
  if (choice.file === "csv") {
    params.set("separator", choice.separator);
    if (choice.payments) params.set("payments", "1");
  }
  return `${route}export/?${params.toString()}`;
}
