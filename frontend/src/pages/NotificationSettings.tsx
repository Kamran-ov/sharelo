import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { api, ApiError, type Me, type Schemas } from "../api";
import { Button, ErrorText, LoadFailure } from "../components/ui";
import { currentSubscription, enableOnThisDevice, forgetDevice, pushSupported } from "../lib/push";
import { inDemo } from "../lib/demo";
import { NotInDemo } from "../components/Demo";

type Prefs = Required<Schemas["NotificationPrefs"]>;
export const prefsKey = ["notification-prefs"] as const;

export const PREF_LABELS: [keyof Prefs, string][] = [
  ["expenses", "Someone else adds an expense in my groups"],
  ["payments", "A payment involving me"],
  ["weekly", "Weekly summary (Monday 08:00)"],
  ["budgets", "A budget reaches 80% or goes over"],
  ["prices", "A subscription changes its price"],
  ["reminders", "Somebody reminds me of an open payment"],
];

export const IPHONE_HINT = "On iPhone, add Sharelo to the Home Screen first (iOS 16.4 or later), then open it from there.";

type DeviceState = "checking" | "on" | "off" | "denied" | "unsupported";

function useDeviceState(): [DeviceState, (s: DeviceState) => void] {
  const [state, setState] = useState<DeviceState>("checking");
  useEffect(() => {
    let live = true;
    if (!pushSupported()) {
      setState("unsupported");
      return;
    }
    currentSubscription()
      .then((sub) => live && setState(sub ? "on" : Notification.permission === "denied" ? "denied" : "off"))
      .catch(() => live && setState("off"));
    return () => {
      live = false;
    };
  }, []);
  return [state, setState];
}

/** Settings → Notifications (ticket 033): hidden without VAPID keys and for guests. */
export default function NotificationSettings({ me }: { me: Me | undefined }) {
  if (inDemo())
    return (
      <div className="space-y-3 rounded-card border border-line bg-card p-4">
        <h2 className="font-heading text-lg font-semibold">Notifications</h2>
        <NotInDemo what="push" />
      </div>
    );
  if (!me?.profile || !me.push_public_key) return null;
  return <Section publicKey={me.push_public_key} />;
}

function Section({ publicKey }: { publicKey: string }) {
  const qc = useQueryClient();
  const [device, setDevice] = useDeviceState();
  const [deviceError, setDeviceError] = useState<string | null>(null);
  const prefs = useQuery({ queryKey: prefsKey, queryFn: () => api<Prefs>("GET", "/notifications") });
  const patch = useMutation({
    mutationFn: (change: Partial<Prefs>) => api<Prefs>("PATCH", "/notifications", change),
    onMutate: async (change) => {
      await qc.cancelQueries({ queryKey: prefsKey });
      const before = qc.getQueryData<Prefs>(prefsKey);
      if (before) qc.setQueryData<Prefs>(prefsKey, { ...before, ...change });
      return { before };
    },
    onError: (_e, _c, ctx) => ctx?.before && qc.setQueryData(prefsKey, ctx.before),
    onSuccess: (saved) => qc.setQueryData(prefsKey, saved),
  });
  const toggleDevice = useMutation({
    mutationFn: async (on: boolean) => {
      if (!on) {
        await forgetDevice();
        return "off" as const;
      }
      const result = await enableOnThisDevice(publicKey);
      return result === "enabled" ? ("on" as const) : result;
    },
    onMutate: () => setDeviceError(null),
    onSuccess: (state) => setDevice(state),
    onError: (e) => setDeviceError(e instanceof ApiError ? e.detail || e.code : "Could not change notifications on this device."),
  });
  const prefError = patch.error instanceof ApiError ? patch.error.detail || patch.error.code : null;
  return (
    <div className="space-y-3 rounded-card border border-line bg-card p-4" data-testid="notifications">
      <h2 className="font-heading text-lg font-semibold">Notifications</h2>
      {device === "unsupported" ? (
        <p className="text-sm text-muted">{IPHONE_HINT}</p>
      ) : (
        <div className="space-y-2">
          <p className="text-sm text-muted" data-testid="device-state">
            {device === "on" ? "On for this device." : device === "denied" ? "Blocked in this browser's settings. Allow notifications for this site, then try again." : device === "checking" ? "Checking…" : "Off for this device."}
          </p>
          <Button className="w-full" variant={device === "on" ? "secondary" : "primary"} disabled={device === "checking" || toggleDevice.isPending} onClick={() => toggleDevice.mutate(device !== "on")}>
            {device === "on" ? "Turn off on this device" : "Enable on this device"}
          </Button>
          {deviceError && <ErrorText>{deviceError}</ErrorText>}
        </div>
      )}
      {prefs.isError && <LoadFailure label="your notification choices" error={prefs.error} retrying={prefs.isFetching} onRetry={() => void prefs.refetch()} />}
      <fieldset className="space-y-1" disabled={!prefs.data || patch.isPending}>
        <legend className="pb-1 text-sm text-muted">Tell me when</legend>
        {PREF_LABELS.map(([key, label]) => (
          <label key={key} className="flex min-h-11 items-center gap-3">
            <input type="checkbox" className="size-5 shrink-0" data-testid={`pref-${key}`} checked={prefs.data?.[key] ?? false} onChange={(e) => patch.mutate({ [key]: e.target.checked })} />
            <span className="min-w-0 break-words">{label}</span>
          </label>
        ))}
      </fieldset>
      {prefError && <ErrorText>{prefError}</ErrorText>}
    </div>
  );
}
