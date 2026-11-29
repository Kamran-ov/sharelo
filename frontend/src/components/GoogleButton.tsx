import { useEffect, useRef } from "react";

declare global {
  interface Window {
    google?: {
      accounts: {
        id: {
          initialize: (cfg: { client_id: string; callback: (r: { credential: string }) => void }) => void;
          renderButton: (el: HTMLElement, opts: Record<string, unknown>) => void;
        };
      };
    };
  }
}

const GIS_SRC = "https://accounts.google.com/gsi/client";

/**
 * Rendered only when /api/me says Google is enabled. /api/me carries no client id, so the id
 * comes from the build (VITE_GOOGLE_CLIENT_ID); wiring real credentials is release-step work.
 */
export default function GoogleButton({
  enabled,
  onCredential,
}: {
  enabled: boolean;
  onCredential: (idToken: string) => void;
}) {
  const clientId = import.meta.env.VITE_GOOGLE_CLIENT_ID as string | undefined;
  const slot = useRef<HTMLDivElement>(null);
  // Callers pass an inline `onCredential`; as an effect dependency it re-initialised Google and,
  // until the script loaded, appended another <script> on every parent render (044 class 23).
  const credentialRef = useRef(onCredential);
  useEffect(() => {
    credentialRef.current = onCredential;
  }, [onCredential]);
  useEffect(() => {
    if (!enabled || !clientId) return;
    const render = () => {
      if (!slot.current || !window.google) return;
      window.google.accounts.id.initialize({
        client_id: clientId,
        callback: (r) => credentialRef.current(r.credential),
      });
      window.google.accounts.id.renderButton(slot.current, { theme: "outline", size: "large" });
    };
    if (window.google) return render();
    const loading = document.querySelector<HTMLScriptElement>(`script[src="${GIS_SRC}"]`);
    if (loading) {
      loading.addEventListener("load", render);
      return () => loading.removeEventListener("load", render);
    }
    const script = document.createElement("script");
    script.src = GIS_SRC;
    script.async = true;
    script.addEventListener("load", render);
    document.head.appendChild(script);
    return () => script.removeEventListener("load", render);
  }, [enabled, clientId]);
  if (!enabled) return null;
  return (
    <div data-testid="google-button" className="flex min-h-11 flex-col items-center">
      <span className="sr-only">Sign in with Google</span>
      <div ref={slot} />
      {!clientId && <p className="text-sm text-muted">Google sign-in is not set up in this build.</p>}
    </div>
  );
}
