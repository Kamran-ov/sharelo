# ADR 028 — Receipt photos are files, written again, and erased only by name

Status: accepted (ticket 070).

- **Files, not database rows.** In Postgres every photo would be in each of the 14 dumps and in every pre-deploy dump. A file never changes
  after the upload, so one backup copy is enough. The price: database and folder can disagree, so the backup check (ADR 026) compares both.
- **`RECEIPTS_DIR` is required with `DEBUG=0`.** Without the volume the files would be inside the container and gone at the next deploy.
- **A photo is never stored as it came.** Its pixels are copied into a new picture, and that is saved as JPEG. Removing the known places
  of a position (EXIF, XMP, a second picture, bytes after the end) would miss the next one. PDFs are stored unchanged; the form says so.
- **The long side shrinks to 2000 px, the short side never below 1000.** A till receipt is long and narrow; with the long side alone,
  1000 × 5000 would become 400 × 2000. Browser and server share the rule and the test table `070_receipt_sizes.json`.
- **50 megapixels for JPEG, 16 for PNG and WebP.** A JPEG can be decoded at a fraction of its size, the others cannot. Measured peak of
  one process at 50 megapixels: JPEG 94 MB, PNG 355 to 689 MB, WebP 831 MB. One picture at a time per worker.
- **The address is checked, not secret.** It holds a random id, but the group check comes first, as on every group route. The name of the
  file on the disk is a different random id and is never sent.
- **No caching.** `no-store` stays (067): after signing out the browser holds nothing. Photos load again each time.
- **PDFs are downloads.** They can hold scripts and forms, which must not run under the app's address.
- **Only a named file is erased.** The daily job erases what a deleted row names, 30 days later. A file that no row names is counted on
  the operator page and stays: with a wrong or empty database, "remove what nobody knows" would remove everything.
- **File before row, in both directions.** Written before the row, removed before the row. Whatever stops half-way leaves a file without
  a row, or a deleted row that the next day finishes. Never a live row without a file.
- **One lock, `$RECEIPTS_DIR/.lock`,** for the backup (dump to last copy), the weekly check and the erasing. All run in the `cron` service.
- **An upload has an id made on the device,** unique among the live receipts of one expense. Sent again after a lost answer it gives the
  first receipt. On another expense it is another upload, so it tells nothing.
- **gunicorn has threads** (2 workers × 4). With one request per worker, two slow uploads would stop the app. The other side:
  `--timeout 120` no longer ends a request that hangs, only a worker whose main loop hangs. So a long transfer is not cut at 120 seconds.

## Known gap

A bank payment that is undone and then split differently becomes new expenses. The receipt stays with the old one and is erased with it.
