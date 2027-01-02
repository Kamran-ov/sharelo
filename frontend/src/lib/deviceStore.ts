import type { Waiting } from "./outbox";
import type { WaitingChange } from "./shoppingQueue";
import { ownName } from "./demo";

/**
 * What Sharelo keeps on this device (073, ADR 030): expenses that wait to be sent, and the last good
 * answers. One IndexedDB database, emptied at sign-out. Everything here may be missing or refuse to
 * work (private windows, a full disk), so every caller has an answer for that.
 */
export interface SavedRead {
  path: string;
  body: unknown;
  /** Milliseconds, the device's clock. */
  at: number;
}

/** Ticket 093: for an answer that carries a revision. One that left before the stored one came must not replace it. After
 *  a minute it does: a database that was restored begins with smaller revisions. */
const IN_FLIGHT_MS = 60_000;
function isOlder(row: SavedRead, stored: SavedRead | undefined): boolean {
  const revision = (r: SavedRead | undefined) => (r?.body as { revision?: number } | null | undefined)?.revision;
  const [a, b] = [revision(row), revision(stored)];
  return a !== undefined && b !== undefined && a < b && row.at - stored!.at < IN_FLIGHT_MS;
}

export type ChangeRow = (stored: Waiting) => Waiting | null | undefined;

export interface DeviceStore {
  /** Raised by every clean-up. An answer asked for before a clean-up is not written after it. */
  epoch(): Promise<number>;
  read(path: string): Promise<SavedRead | undefined>;
  saveRead(row: SavedRead, epoch: number): Promise<void>;
  /** Whose answers these are; null when nobody's yet. */
  owner(): Promise<string | null>;
  setOwner(owner: string): Promise<void>;
  waiting(): Promise<Waiting[]>;
  /** Resolves once the row is stored for good. After `signal` has fired it either rejects and nothing was stored, or
   *  resolves because the write could not be stopped any more. */
  putWaiting(row: Waiting, signal?: AbortSignal): Promise<void>;
  /**
   * The one way to change or remove a waiting row (087). `change` gets the row as it is stored NOW and answers with the
   * new one (also under a new id), null = remove, undefined = leave it; reading and writing are one transaction, so what
   * another tab did in between is never overwritten unseen. Resolves to the row afterwards, or null when there is none.
   */
  changeWaiting(id: string, change: ChangeRow, signal?: AbortSignal): Promise<Waiting | null>;
  /**
   * Ticket 093: changes to shopping lists lie in the store of the waiting expenses, told apart by `v`. A store of their
   * own would need a new version of the database, and after a rollback the older app could not open it any more, so the
   * expenses in it would be out of reach.
   */
  changes(): Promise<WaitingChange[]>;
  /** All or none, each after everything stored before (`n`). `signal` as in `putWaiting`. */
  putChanges(rows: WaitingChange[], signal?: AbortSignal): Promise<void>;
  /** In one transaction: these are gone, those stay as given, and these are the saved lists from now on. */
  settleChanges(gone: string[], stay: WaitingChange[], reads?: SavedRead[], epoch?: number): Promise<void>;
  eraseReads(): Promise<void>;
  eraseAll(): Promise<void>;
}

export const MAX_READS = 200;
export const MAX_READ_AGE_MS = 30 * 24 * 60 * 60 * 1000;

/** The addresses to drop so that at most MAX_READS stay, the oldest first. */
export function surplus(rows: { path: string; at: number }[], now: number): string[] {
  const kept = rows.filter((r) => now - r.at <= MAX_READ_AGE_MS).sort((a, b) => b.at - a.at);
  const stay = new Set(kept.slice(0, MAX_READS).map((r) => r.path));
  return rows.filter((r) => !stay.has(r.path)).map((r) => r.path);
}

const done = (tx: IDBTransaction) =>
  new Promise<void>((resolve, reject) => {
    tx.oncomplete = () => resolve();
    tx.onabort = tx.onerror = () => reject(tx.error ?? new Error("the browser refused to write"));
  });
const calledOff = (signal: AbortSignal) =>
  new Promise<never>((_, reject) => {
    if (signal.aborted) reject(signal.reason as Error);
    signal.addEventListener("abort", () => reject(signal.reason as Error), { once: true });
  });
const result = <T>(r: IDBRequest<T>) =>
  new Promise<T>((resolve, reject) => {
    r.onsuccess = () => resolve(r.result);
    r.onerror = () => reject(r.error);
  });

class IndexedDbStore implements DeviceStore {
  private db: Promise<IDBDatabase> | null = null;

  private open(): Promise<IDBDatabase> {
    this.db ??= new Promise<IDBDatabase>((resolve, reject) => {
      const req = indexedDB.open(ownName("sharelo"), 1);
      req.onupgradeneeded = () => {
        req.result.createObjectStore("waiting", { keyPath: "id" });
        req.result.createObjectStore("reads", { keyPath: "path" });
        req.result.createObjectStore("meta");
      };
      req.onsuccess = () => {
        // iOS closes a database of a page that was in the background; the next call opens it again.
        req.result.onclose = () => (this.db = null);
        req.result.onversionchange = () => {
          req.result.close();
          this.db = null;
        };
        resolve(req.result);
      };
      req.onerror = () => reject(req.error);
    }).catch((e: unknown) => {
      this.db = null;
      throw e;
    });
    return this.db;
  }

  private async tx(stores: string[], mode: IDBTransactionMode, options?: IDBTransactionOptions): Promise<IDBTransaction> {
    try {
      return (await this.open()).transaction(stores, mode, options);
    } catch (e) {
      if (!(e instanceof DOMException && e.name === "InvalidStateError")) throw e;
      this.db = null; // closed under us
      return (await this.open()).transaction(stores, mode, options);
    }
  }

  /** A write of waiting rows that is over only when it is on the disk, and that `signal` can call off. */
  private async write(signal: AbortSignal | undefined, work: (waiting: IDBObjectStore) => void): Promise<void> {
    const opening = this.tx(["waiting"], "readwrite", { durability: "strict" });
    const tx = await (signal ? Promise.race([opening, calledOff(signal)]) : opening);
    signal?.throwIfAborted();
    const finished = done(tx);
    const stop = () => {
      try {
        tx.abort();
      } catch {
        // It is being completed already: then its result counts.
      }
    };
    signal?.addEventListener("abort", stop);
    try {
      work(tx.objectStore("waiting"));
      await finished;
    } finally {
      signal?.removeEventListener("abort", stop);
    }
  }

  async epoch() {
    const tx = await this.tx(["meta"], "readonly");
    return ((await result(tx.objectStore("meta").get("epoch"))) as number | undefined) ?? 0;
  }
  async read(path: string) {
    const tx = await this.tx(["reads"], "readonly");
    return (await result(tx.objectStore("reads").get(path))) as SavedRead | undefined;
  }
  async saveRead(row: SavedRead, epoch: number) {
    const tx = await this.tx(["reads", "meta"], "readwrite");
    const finished = done(tx);
    const meta = tx.objectStore("meta").get("epoch");
    meta.onsuccess = () => {
      if (((meta.result as number | undefined) ?? 0) !== epoch) return;
      const reads = tx.objectStore("reads");
      const stored = reads.get(row.path);
      stored.onsuccess = () => {
        if (isOlder(row, stored.result as SavedRead | undefined)) return;
        reads.put(row);
        const all = reads.getAll();
        all.onsuccess = () => surplus(all.result as SavedRead[], row.at).forEach((p) => reads.delete(p));
      };
    };
    await finished;
  }
  async owner() {
    const tx = await this.tx(["meta"], "readonly");
    return ((await result(tx.objectStore("meta").get("owner"))) as string | undefined) ?? null;
  }
  async setOwner(owner: string) {
    const tx = await this.tx(["meta"], "readwrite");
    tx.objectStore("meta").put(owner, "owner");
    await done(tx);
  }
  async waiting() {
    const tx = await this.tx(["waiting"], "readonly");
    return (await result(tx.objectStore("waiting").getAll())) as Waiting[];
  }
  putWaiting(row: Waiting, signal?: AbortSignal) {
    return this.write(signal, (waiting) => void waiting.put(row));
  }
  async changeWaiting(id: string, change: ChangeRow, signal?: AbortSignal) {
    let after: Waiting | null = null;
    await this.write(signal, (waiting) => {
      const req = waiting.get(id);
      req.onsuccess = () => {
        const stored = req.result as Waiting | undefined;
        if (!stored) return;
        const next = change(stored);
        after = next === undefined ? stored : next;
        if (next === undefined) return;
        if (next?.id !== id) waiting.delete(id);
        if (next) waiting.put(next);
      };
    });
    return after;
  }
  async changes() {
    return ((await this.waiting()) as (Waiting | WaitingChange)[]).filter(isChange);
  }
  putChanges(rows: WaitingChange[], signal?: AbortSignal) {
    return this.write(signal, (waiting) => {
      const req = waiting.getAll();
      req.onsuccess = () => {
        const last = lastN(req.result as (Waiting | WaitingChange)[]);
        rows.forEach((r, i) => waiting.put({ ...r, n: last + 1 + i }));
      };
    });
  }
  async settleChanges(gone: string[], stay: WaitingChange[], reads: SavedRead[] = [], epoch = 0) {
    const tx = await this.tx(["waiting", "reads", "meta"], "readwrite", { durability: "strict" });
    const finished = done(tx);
    const waiting = tx.objectStore("waiting");
    // After a clean-up nothing of the time before it is written.
    const meta = tx.objectStore("meta").get("epoch");
    meta.onsuccess = () => {
      if (reads.length > 0 && ((meta.result as number | undefined) ?? 0) !== epoch) return;
      gone.forEach((id) => waiting.delete(id));
      stay.forEach((r) => waiting.put(r));
      for (const read of reads) {
        const stored = tx.objectStore("reads").get(read.path);
        stored.onsuccess = () => {
          if (!isOlder(read, stored.result as SavedRead | undefined)) tx.objectStore("reads").put(read);
        };
      }
    };
    await finished;
  }
  private async erase(stores: ("reads" | "waiting")[]) {
    const tx = await this.tx([...stores, "meta"], "readwrite");
    const finished = done(tx);
    for (const s of stores) tx.objectStore(s).clear();
    const meta = tx.objectStore("meta");
    meta.delete("owner");
    const req = meta.get("epoch");
    req.onsuccess = () => meta.put(((req.result as number | undefined) ?? 0) + 1, "epoch");
    await finished;
  }
  eraseReads() {
    return this.erase(["reads"]);
  }
  eraseAll() {
    return this.erase(["reads", "waiting"]);
  }
}

/** 2: the app of 093 reads them too. 3: kinds of change it does not know (094). Anything else is not ours. */
const isChange = (r: Waiting | WaitingChange): r is WaitingChange => r.v === 2 || r.v === 3;
const lastN = (rows: (Waiting | WaitingChange)[]) => Math.max(0, ...rows.map((r) => (isChange(r) ? r.n : 0)));

/** The same rules without a browser database: for tests, and for shopping lists in a browser that stores nothing. */
export class MemoryStore implements DeviceStore {
  private n = 0;
  private who: string | null = null;
  reads = new Map<string, SavedRead>();
  rows = new Map<string, Waiting>();
  epoch = async () => this.n;
  read = async (path: string) => structuredClone(this.reads.get(path));
  saveRead = async (row: SavedRead, epoch: number) => {
    if (epoch !== this.n || isOlder(row, this.reads.get(row.path))) return;
    this.reads.set(row.path, structuredClone(row));
    surplus([...this.reads.values()], row.at).forEach((p) => this.reads.delete(p));
  };
  owner = async () => this.who;
  setOwner = async (owner: string) => void (this.who = owner);
  /** Everything, as the browser's store answers; the outbox reads only its own `v`. */
  waiting = async () => [...this.rows.values()].map((r) => ({ ...r }));
  putWaiting = async (row: Waiting, _signal?: AbortSignal) => void this.rows.set(row.id, { ...row });
  changeWaiting = async (id: string, change: ChangeRow, _signal?: AbortSignal) => {
    const stored = this.rows.get(id);
    if (!stored) return null;
    const next = change({ ...stored });
    if (next === undefined) return { ...stored };
    this.rows.delete(id);
    if (next) this.rows.set(next.id, { ...next });
    return next;
  };
  private all = () => this.rows as Map<string, Waiting | WaitingChange>;
  changes = async () => [...this.all().values()].filter(isChange).map((r) => structuredClone(r));
  putChanges = async (rows: WaitingChange[], _signal?: AbortSignal) => {
    const last = lastN([...this.all().values()]);
    rows.forEach((r, i) => this.all().set(r.id, structuredClone({ ...r, n: last + 1 + i })));
  };
  settleChanges = async (gone: string[], stay: WaitingChange[], reads: SavedRead[] = [], epoch = 0) => {
    if (reads.length > 0 && epoch !== this.n) return;
    gone.forEach((id) => this.rows.delete(id));
    stay.forEach((r) => this.all().set(r.id, structuredClone(r)));
    for (const read of reads) if (!isOlder(read, this.reads.get(read.path))) this.reads.set(read.path, structuredClone(read));
  };
  eraseReads = async () => {
    this.reads.clear();
    this.who = null;
    this.n++;
  };
  eraseAll = async () => {
    this.rows.clear();
    await this.eraseReads();
  };
}

function find(): DeviceStore | null {
  try {
    return typeof indexedDB === "undefined" ? null : new IndexedDbStore();
  } catch {
    return null; // a browser that forbids even the look
  }
}

let store: DeviceStore | null = find();

/** null: this browser keeps nothing, and the app works as it did before 073. */
export const device = (): DeviceStore | null => store;
export const setStoreForTests = (s: DeviceStore | null) => void (store = s);
