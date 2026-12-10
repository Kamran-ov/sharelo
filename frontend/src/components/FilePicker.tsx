// Ticket 060 §3: the one upload control for bank files — a real "Choose file" button and a drop
// zone, the chosen file's name shown after choosing; a 44 px+ tap target on phone.
import { useId, useRef, useState, type DragEvent } from "react";

import Icon from "./Icon";

export const BANK_FILE_ACCEPT = ".csv,.xlsx,text/csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";

export default function FilePicker({
  label,
  file,
  onFile,
  disabled = false,
  accept = BANK_FILE_ACCEPT,
  testId = "file-picker",
}: {
  label: string;
  file: File | null;
  onFile: (file: File) => void;
  disabled?: boolean;
  accept?: string;
  testId?: string;
}) {
  const input = useRef<HTMLInputElement>(null);
  const id = useId();
  const [over, setOver] = useState(false);

  const drop = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setOver(false);
    const dropped = e.dataTransfer.files?.[0];
    if (dropped && !disabled) onFile(dropped);
  };

  return (
    <div
      data-testid={testId}
      className={`flex flex-col gap-2 rounded-card border-2 border-dashed p-4 sm:flex-row sm:items-center ${over ? "border-primary bg-highlight-soft" : "border-line bg-card"}`}
      onDragOver={(e) => {
        e.preventDefault();
        if (!disabled) setOver(true);
      }}
      onDragLeave={() => setOver(false)}
      onDrop={drop}
    >
      <input
        ref={input}
        id={id}
        type="file"
        accept={accept}
        aria-label={label}
        disabled={disabled}
        className="sr-only"
        onChange={(e) => {
          const picked = e.target.files?.[0];
          if (picked) onFile(picked);
          e.target.value = "";
        }}
      />
      <button
        type="button"
        disabled={disabled}
        className="inline-flex min-h-12 items-center justify-center gap-2 rounded-md border border-line bg-card px-4 font-medium text-ink disabled:opacity-50"
        onClick={() => input.current?.click()}
      >
        <Icon name="upload" size={18} />
        Choose file
      </button>
      <span className="min-w-0 break-words text-sm text-muted" data-testid={`${testId}-name`}>
        {file ? file.name : `${label} — or drop it here (CSV or XLSX)`}
      </span>
    </div>
  );
}
