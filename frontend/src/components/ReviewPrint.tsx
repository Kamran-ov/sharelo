// Ticket 065: "Print or save as PDF". A print-only copy of the model beside the app; styles in
// styles/print.css show it instead of the app, only while it is mounted, so an ordinary Ctrl+P
// prints the page as before.
import { useEffect, useRef } from "react";
import { createPortal } from "react-dom";

import { PRINT_VIEW, useHoldLayout } from "../desktop/useIsDesktop";
import type { ReviewModel } from "../lib/yearReview";
import { ReviewCard, ReviewHeadline } from "./ReviewSections";

/** False in some in-app browsers, which have no print dialog. */
export const canPrint = () => typeof window.print === "function";

export default function ReviewPrint({ model, onDone }: { model: ReviewModel; onDone: () => void }) {
  // Paper is narrower than 1024 px. A swap would unmount this view and print the app instead, with every amount the
  // person chose to hide (065).
  useHoldLayout();
  const doneRef = useRef(onDone);
  useEffect(() => {
    doneRef.current = onDone;
  }, [onDone]);
  const { title } = model;
  useEffect(() => {
    // The browser names the PDF after the page title.
    const before = document.title;
    document.title = title;
    const done = () => doneRef.current();
    window.addEventListener("afterprint", done);
    window.print();
    return () => {
      window.removeEventListener("afterprint", done);
      document.title = before;
    };
  }, [title]);
  return createPortal(
    <div className={PRINT_VIEW} data-testid="review-print">
      <h1 className="font-heading text-2xl font-semibold">{model.title}</h1>
      <ReviewHeadline model={model} />
      {model.sections.map((s) => (
        <ReviewCard key={s.key} section={s} wide />
      ))}
    </div>,
    document.body,
  );
}
