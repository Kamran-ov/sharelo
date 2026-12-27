import type { Waiting } from "./outbox";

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

export interface DeviceStore {
  /** Raised by every clean-up. An answer asked for before a clean-up is not written after it. */
  epoch(): Promise<number>;
  read(path: string): Promise<SavedRead | undefined>;
  saveRead(row: SavedRead, epoch: number): Promise<void>;
  /** Whose answers these are; null when nobody's yet. */
  owner(): Promise<string | null>;
  setOwner(owner: string): Promise<void>;
  waiting(): Promise<Waiting[]>;
  /** Writes `row` and, in the same transaction, removes `insteadOf`. */
  putWaiting(row: Waiting, insteadOf?: string): Promise<void>;
  /** Changes a row that is still there; never brings one back. False when it is gone. */
  patchWaiting(id: string, patch: Partial<Waiting>): Promise<boolean>;
  dropWaiting(id: string): Promise<void>;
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
const result = <T>(r: IDBRequest<T>) =>
  new Promise<T>((resolve, reject) => {
    r.onsuccess = () => resolve(r.result);
    r.onerror = () => reject(r.error);
  });

class IndexedDbStore implements DeviceStore {
  private db: Promise<IDBDatabase> | null = null;

  private open(): Promise<IDBDatabase> {
    this.db ??= new Promise<IDBDatabase>((resolve, reject) => {
      const req = indexedDB.open("sharelo", 1);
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

  private async tx(stores: string[], mode: IDBTransactionMode): Promise<IDBTransaction> {
    try {
      return (await this.open()).transaction(stores, mode);
    } catch (e) {
      if (!(e instanceof DOMException && e.name === "InvalidStateError")) throw e;
      this.db = null; // closed under us
      return (await this.open()).transaction(stores, mode);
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
      reads.put(row);
      const all = reads.getAll();
      all.onsuccess = () => surplus(all.result as SavedRead[], row.at).forEach((p) => reads.delete(p));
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
  async putWaiting(row: Waiting, insteadOf?: string) {
    const tx = await this.tx(["waiting"], "readwrite");
    if (insteadOf !== undefined) tx.objectStore("waiting").delete(insteadOf);
    tx.objectStore("waiting").put(row);
    await done(tx);
  }
  async patchWaiting(id: string, patch: Partial<Waiting>) {
    const tx = await this.tx(["waiting"], "readwrite");
    const finished = done(tx);
    const store = tx.objectStore("waiting");
    const req = store.get(id);
    let there = false;
    req.onsuccess = () => {
      if (!req.result) return;
      there = true;
      store.put({ ...(req.result as Waiting), ...patch });
    };
    await finished;
    return there;
  }
  async dropWaiting(id: string) {
    const tx = await this.tx(["waiting"], "readwrite");
    tx.objectStore("waiting").delete(id);
    await done(tx);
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

/** For tests, and nothing else: the same rules without a browser database. */
export class MemoryStore implements DeviceStore {
  private n = 0;
  private who: string | null = null;
  reads = new Map<string, SavedRead>();
  rows = new Map<string, Waiting>();
  epoch = async () => this.n;
  read = async (path: string) => structuredClone(this.reads.get(path));
  saveRead = async (row: SavedRead, epoch: number) => {
    if (epoch !== this.n) return;
    this.reads.set(row.path, structuredClone(row));
    surplus([...this.reads.values()], row.at).forEach((p) => this.reads.delete(p));
  };
  owner = async () => this.who;
  setOwner = async (owner: string) => void (this.who = owner);
  waiting = async () => [...this.rows.values()].map((r) => ({ ...r }));
  putWaiting = async (row: Waiting, insteadOf?: string) => {
    if (insteadOf !== undefined) this.rows.delete(insteadOf);
    this.rows.set(row.id, { ...row });
  };
  patchWaiting = async (id: string, patch: Partial<Waiting>) => {
    const row = this.rows.get(id);
    if (row) this.rows.set(id, { ...row, ...patch });
    return row !== undefined;
  };
  dropWaiting = async (id: string) => void this.rows.delete(id);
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
