import { mkdtempSync, rmSync } from "node:fs";
import http from "node:http";
import type { Socket } from "node:net";
import os from "node:os";
import path from "node:path";

import { chromium, expect, request, type APIRequestContext, type BrowserContext, type Page } from "@playwright/test";

import { backendPort } from "../playwright.config";
import { HOME, worker } from "./helpers";

/**
 * Ticket 073. `context.setOffline()` does not reach the service worker's own requests in Chromium, so the
 * browser talks to a forwarding proxy, and "offline" is closing it: the origin really stops answering.
 */
type Fault = { method?: string; path: RegExp; act: "lose the answer" | { status: number; body: string; type?: string } | { hold: Promise<void> } };

export class Line {
  private server: http.Server | null = null;
  private sockets = new Set<Socket>();
  private faults: Fault[] = [];
  /** What reached the proxy, "POST /api/groups/1/expenses/". */
  readonly seen: string[] = [];

  constructor(
    readonly port: number,
    private target: number,
  ) {}

  /** The next matching requests meet this fault, until `heal()`. */
  break(fault: Fault) {
    this.faults.push(fault);
  }
  heal() {
    this.faults = [];
  }
  count(method: string, match: RegExp): number {
    return this.seen.filter((s) => s.startsWith(`${method} `) && match.test(s)).length;
  }

  up(): Promise<void> {
    if (this.server) return Promise.resolve();
    const server = http.createServer((req, res) => void this.forward(req, res));
    server.on("connection", (socket) => {
      this.sockets.add(socket);
      socket.on("close", () => this.sockets.delete(socket));
    });
    this.server = server;
    return new Promise((resolve) => server.listen(this.port, "localhost", () => resolve()));
  }

  down(): Promise<void> {
    const server = this.server;
    this.server = null;
    if (!server) return Promise.resolve();
    return new Promise((done) => {
      this.sockets.forEach((s) => s.destroy());
      server.close(() => done());
    });
  }

  private async forward(req: http.IncomingMessage, res: http.ServerResponse) {
    this.seen.push(`${req.method} ${req.url}`);
    const fault = this.faults.find((f) => (!f.method || f.method === req.method) && f.path.test(req.url ?? ""))?.act;
    if (typeof fault === "object" && "status" in fault) {
      req.resume();
      res.writeHead(fault.status, { "Content-Type": fault.type ?? "application/json" });
      res.end(fault.body);
      return;
    }
    if (typeof fault === "object") await fault.hold;
    const upstream = http.request({ host: "localhost", port: this.target, path: req.url, method: req.method, headers: req.headers }, (up) => {
      if (fault === "lose the answer") {
        // The server has finished: only now is the line cut.
        up.resume();
        up.on("end", () => res.socket?.destroy());
        return;
      }
      res.writeHead(up.statusCode ?? 502, up.headers);
      up.pipe(res);
    });
    upstream.on("error", () => res.destroy());
    req.pipe(upstream);
  }
}

/** One phone (or computer) with its own profile folder, so that closing it is a real close. */
export class Device {
  private context: BrowserContext | null = null;
  readonly line: Line;
  private folder = mkdtempSync(path.join(os.tmpdir(), "sharelo-e2e-"));

  constructor(
    private slot = 0,
    private viewport = { width: 390, height: 844 },
  ) {
    // A port per worker and device, so parallel workers never collide (034).
    this.line = new Line(8300 + worker() * 4 + slot, backendPort(worker()));
  }

  async open(): Promise<Page> {
    this.context = await chromium.launchPersistentContext(this.folder, {
      baseURL: `http://localhost:${this.line.port}`,
      viewport: this.viewport,
      ...(this.viewport.width < 1024 ? { hasTouch: true, isMobile: true } : {}),
      ...(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {}),
    });
    return this.context.pages()[0] ?? this.context.newPage();
  }
  async close() {
    await this.context?.close();
    this.context = null;
  }
  async throwAway() {
    await this.close();
    await this.line.down();
    rmSync(this.folder, { recursive: true, force: true });
  }
}

/** Alice's or Bea's own session straight at the server, past the proxy: what the server really has. */
export class Server {
  private constructor(private ctx: APIRequestContext) {}

  static async as(email: string): Promise<Server> {
    const ctx = await request.newContext({ baseURL: `http://localhost:${backendPort(worker())}` });
    await ctx.get("/api/me");
    const s = new Server(ctx);
    await s.call("POST", "/auth/login", { email, password: "password1234" });
    return s;
  }
  async call<T = unknown>(method: string, url: string, data?: unknown): Promise<T> {
    const token = (await this.ctx.storageState()).cookies.find((c) => c.name === "csrftoken")?.value ?? "";
    const res = await this.ctx.fetch(`/api${url}`, { method, data, headers: { "X-CSRFToken": token } });
    expect(res.ok(), `${method} ${url} -> ${res.status()} ${await res.text()}`).toBe(true);
    return (res.status() === 204 ? undefined : await res.json()) as T;
  }
  async rows(group = HOME) {
    return (await this.call<{ results: { id: number; description: string; amount_cents: number; original_amount_cents: number; original_currency: string; rate_used: string }[] }>("GET", `/groups/${group}/expenses/`)).results;
  }
  async close() {
    await this.ctx.dispose();
  }
}

/** The kept app answers page loads only once its worker controls the page (see pwa.spec.ts). */
export async function appIsKept(page: Page) {
  await page.evaluate(() => navigator.serviceWorker.ready);
  if (await page.evaluate(() => navigator.serviceWorker.controller === null)) await page.reload();
  await page.waitForFunction(() => navigator.serviceWorker.controller !== null);
}

/** Signs in and opens a group once, so that it is on the device. */
export async function openOnline(page: Page, group = HOME, email = "a@example.com") {
  await page.goto("/login");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill("password1234");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL(/\/groups$/);
  await page.goto(`/g/${group}/expenses`);
  await appIsKept(page);
  await expect(page.getByRole("button", { name: "Add expense" })).toBeEnabled();
  await page.waitForLoadState("networkidle");
}

/**
 * 087: a slow device. Every write of a waiting expense stays open for `ms`, so that a page that goes away too early
 * loses it every time and not once in twenty. Call it before the page is loaded; `deviceSpeed` changes it later.
 */
export async function slowDevice(page: Page, ms: number) {
  await page.addInitScript((start) => {
    const w = window as unknown as { holdMs: number };
    w.holdMs = start;
    const put = IDBObjectStore.prototype.put;
    IDBObjectStore.prototype.put = function (this: IDBObjectStore, ...args: [unknown, IDBValidKey?]) {
      const request = put.apply(this, args);
      if (this.name === "waiting" && w.holdMs > 0) {
        const until = performance.now() + w.holdMs;
        const again = () => {
          if (performance.now() < until) this.count().onsuccess = again;
        };
        again();
      }
      return request;
    };
  }, ms);
}
export const deviceSpeed = (page: Page, ms: number) => page.evaluate((v) => void ((window as unknown as { holdMs: number }).holdMs = v), ms);

export async function addByLine(page: Page, line: string) {
  await page.getByRole("button", { name: "Add expense" }).click();
  await page.getByLabel("In one line").fill(line);
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(page.getByLabel("In one line")).toHaveCount(0);
}

/** The server answers again, and the browser says so, as it does when a phone finds its network. */
export async function backOnline(page: Page, device: Device) {
  await device.line.up();
  await page.evaluate(() => window.dispatchEvent(new Event("online")));
}

export const waiting = (page: Page) => page.getByTestId("waiting-row");

/** Everything this origin keeps in the browser, as one text: databases, caches with their bodies, storages. */
export async function dumpStorage(page: Page): Promise<string> {
  return page.evaluate(async () => {
    const out: string[] = [];
    const text = async (v: unknown): Promise<string> => {
      if (v instanceof Blob) return new TextDecoder("latin1").decode(await v.arrayBuffer());
      if (v instanceof ArrayBuffer) return new TextDecoder("latin1").decode(v);
      if (Array.isArray(v)) return (await Promise.all(v.map(text))).join("\n");
      if (v && typeof v === "object") return (await Promise.all(Object.entries(v).map(async ([k, x]) => `${k}=${await text(x)}`))).join("\n");
      return String(v);
    };
    for (const { name } of await indexedDB.databases()) {
      if (!name) continue;
      const db = await new Promise<IDBDatabase>((ok, no) => {
        const r = indexedDB.open(name);
        r.onsuccess = () => ok(r.result);
        r.onerror = () => no(r.error);
      });
      for (const store of db.objectStoreNames) {
        const all = await new Promise<unknown[]>((ok, no) => {
          const r = db.transaction(store).objectStore(store).getAll();
          r.onsuccess = () => ok(r.result);
          r.onerror = () => no(r.error);
        });
        for (const v of all) out.push(`[${name}/${store}] ${await text(v)}`);
      }
      db.close();
    }
    for (const name of await caches.keys()) {
      const cache = await caches.open(name);
      for (const req of await cache.keys()) {
        const url = new URL(req.url).pathname;
        // The app's own code and fonts, the same for everybody, are named but not read.
        out.push(`[cache ${name}] ${url} ${/^\/(assets|fonts)\//.test(url) ? "" : await (await cache.match(req))!.text()}`);
      }
    }
    for (const [name, s] of [["localStorage", localStorage], ["sessionStorage", sessionStorage]] as const)
      for (let i = 0; i < s.length; i++) out.push(`[${name}] ${s.key(i)}=${s.getItem(s.key(i)!)}`);
    return out.join("\n");
  });
}

/** Screenshots of 073, light and dark. */
export async function shots(page: Page, name: string) {
  for (const colorScheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme });
    await page.screenshot({ path: path.resolve(process.cwd(), "../docs/screenshots/073", `${name}-${colorScheme}.png`) });
  }
  await page.emulateMedia({ colorScheme: "light" });
}
