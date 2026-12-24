// Ticket 065: what the "Share" sheet (phone) and side panel (desktop) hold. The choice is made
// before anything is drawn: the image and the print view get a model built without amounts.
import { useCallback, useState } from "react";

import ReviewPrint, { canPrint } from "../components/ReviewPrint";
import Toast from "../components/Toast";
import { Button, ErrorText, segItem, SEG_TRACK } from "../components/ui";
import { renderReviewPng } from "../lib/reviewImage";
import { shareImage } from "../lib/share";
import { reviewFileName, reviewModel, type ReviewContext, type ReviewModel, type YearReview } from "../lib/yearReview";

export default function YearReviewShare({ report, context }: { report: YearReview; context: ReviewContext }) {
  const [amounts, setAmounts] = useState(false);
  const [printing, setPrinting] = useState<ReviewModel | null>(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  const model = reviewModel(report, context, { amounts });
  const closeNotice = useCallback(() => setNotice(null), []);
  const donePrinting = useCallback(() => setPrinting(null), []);

  const onImage = () => {
    setBusy(true);
    setFailed(null);
    renderReviewPng(model)
      .then((blob) => shareImage(blob, reviewFileName(model)))
      .then((outcome) => outcome === "downloaded" && setNotice("Image downloaded"))
      .catch(() => setFailed("Could not make the image."))
      .finally(() => setBusy(false));
  };
  const onPrint = () => {
    setFailed(null);
    if (canPrint()) setPrinting(model);
    else setFailed("Printing is not available here. Save the image instead.");
  };

  return (
    <div className="space-y-4">
      <div role="group" aria-label="What to show" className={SEG_TRACK}>
        <button type="button" aria-pressed={!amounts} className={segItem(!amounts)} onClick={() => setAmounts(false)}>
          Only percentages
        </button>
        <button type="button" aria-pressed={amounts} className={segItem(amounts)} onClick={() => setAmounts(true)}>
          With amounts
        </button>
      </div>
      <p className="text-sm text-muted">
        {amounts ? "Every amount is in the image and the PDF." : "Percentages only. Someone who knows one of the amounts could work out the others."}
      </p>
      <div className="flex flex-col gap-3">
        <Button variant="primary" disabled={busy} onClick={onImage}>
          {busy ? "Making the image…" : "Save as image"}
        </Button>
        <Button disabled={printing !== null} onClick={onPrint}>
          Print or save as PDF
        </Button>
      </div>
      {failed && <ErrorText>{failed}</ErrorText>}
      {notice && <Toast message={notice} onDone={closeNotice} />}
      {printing && <ReviewPrint model={printing} onDone={donePrinting} />}
    </div>
  );
}
