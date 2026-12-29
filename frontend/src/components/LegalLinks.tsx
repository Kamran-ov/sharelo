import { Link } from "react-router-dom";

const LINK = "font-medium text-primary underline";

/** 084: Account, the join page and the sign-in page. */
export function LegalLinks({ className = "" }: { className?: string }) {
  return (
    <p className={`text-sm text-muted ${className}`} data-testid="legal-links">
      <Link to="/privacy" className={LINK}>
        Privacy
      </Link>
      {" · "}
      <Link to="/terms" className={LINK}>
        Terms
      </Link>
    </p>
  );
}

/** Right above the button that creates an account. A new tab, so that nothing typed is lost. */
export function AcceptTerms() {
  return (
    <p className="text-sm text-muted" data-testid="accept-terms">
      By creating an account you accept the{" "}
      <Link to="/terms" target="_blank" className={LINK}>
        terms
      </Link>
      . The{" "}
      <Link to="/privacy" target="_blank" className={LINK}>
        privacy page
      </Link>{" "}
      says what is stored and who can read it.
    </p>
  );
}
