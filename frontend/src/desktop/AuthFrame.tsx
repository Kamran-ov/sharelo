import { Outlet } from "react-router-dom";

/**
 * The public pages on desktop (055 §7): sign-in, sign-up, join/claim, password reset, email
 * verification and email change. The page itself is unchanged (a form in a card); the frame
 * centres it in a column of `--auth-width` instead of stretching it across the screen.
 */
export default function AuthFrame() {
  return (
    <div className="flex min-h-dvh items-center justify-center px-6 py-10">
      <div className="w-full max-w-(--auth-width)" data-desktop-screen="auth" data-testid="auth-frame">
        <Outlet />
      </div>
    </div>
  );
}
