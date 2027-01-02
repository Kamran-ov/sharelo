import { api } from "../api";
import { forgetGroup } from "./lastGroup";
import { forgetPayQuestions } from "./payQuestion";
import { clearDevice } from "./outbox";
import { clearShopping } from "./shoppingQueue";
import { forgetUploads } from "./receiptUploads";

/** Web Push on this device (ticket 033). The server never sees anything but the subscription. */

export function pushSupported(): boolean {
  return typeof window !== "undefined" && "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;
}

/** VAPID public key (base64url) → the bytes `pushManager.subscribe` wants. */
export function urlBase64ToUint8Array(base64url: string): Uint8Array {
  const padded = (base64url + "=".repeat((4 - (base64url.length % 4)) % 4)).replace(/-/g, "+").replace(/_/g, "/");
  const raw = atob(padded);
  return Uint8Array.from(raw, (c) => c.charCodeAt(0));
}

async function registration(): Promise<ServiceWorkerRegistration | null> {
  if (!pushSupported()) return null;
  return (await navigator.serviceWorker.getRegistration()) ?? null;
}

export async function currentSubscription(): Promise<PushSubscription | null> {
  const reg = await registration();
  return reg ? reg.pushManager.getSubscription() : null;
}

export type EnableResult = "enabled" | "denied" | "unsupported";

export async function enableOnThisDevice(publicKey: string): Promise<EnableResult> {
  if (!pushSupported()) return "unsupported";
  const permission = await Notification.requestPermission();
  if (permission !== "granted") return "denied";
  const reg = await navigator.serviceWorker.ready;
  const sub =
    (await reg.pushManager.getSubscription()) ??
    (await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: urlBase64ToUint8Array(publicKey) as BufferSource }));
  await register(sub);
  return "enabled";
}

/** A new password ends every device's notifications on the server (067), and so may a sign-in
 * with Google. This browser asked for them and still holds its subscription, so it registers
 * itself again; without this the switch says "on" and nothing arrives. Never asks for
 * permission, never fails the sign-in it follows. */
export async function keepThisDevice(me: { push_public_key?: string | null } | undefined): Promise<void> {
  try {
    if (!me?.push_public_key) return;
    const sub = await currentSubscription();
    if (sub) await register(sub);
  } catch {
    // Settings → Notifications still turns it on by hand.
  }
}

async function register(sub: PushSubscription): Promise<void> {
  const json = sub.toJSON();
  await api("POST", "/push/subscriptions", { endpoint: sub.endpoint, keys: { p256dh: json.keys?.p256dh ?? "", auth: json.keys?.auth ?? "" } });
}

/** Stop this device: server row first (so no push is sent to it), then the browser's own. */
export async function forgetDevice(): Promise<void> {
  const sub = await currentSubscription();
  if (!sub) return;
  // 038: only after the server agreed. A refused DELETE keeps the browser subscribed, so the
  // toggle and the server still tell the same story and the user can retry.
  await api("DELETE", "/push/subscriptions", { endpoint: sub.endpoint });
  await sub.unsubscribe();
}

/** Sign-out never fails because of push: offline, no worker or a refused DELETE still signs out. */
export async function signOut(): Promise<void> {
  try {
    await forgetDevice();
  } catch {
    // The subscribe upsert moves the endpoint to whoever registers it next; leaving the device
    // still drops the browser's own subscription.
    try {
      await (await currentSubscription())?.unsubscribe();
    } catch {
      // no worker / already gone
    }
  }
  await api("POST", "/auth/logout");
  await forgetThisPerson();
}

/** Nothing of whoever used this browser stays in it (073): after signing out, and after deleting the account. */
export async function forgetThisPerson(): Promise<void> {
  forgetGroup();
  forgetUploads();
  forgetPayQuestions();
  clearShopping();
  await clearDevice().catch(() => undefined);
}
