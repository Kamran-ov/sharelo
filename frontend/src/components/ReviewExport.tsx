// Tickets 065 and 082: a `ReviewModel` as an image or as a print view. The model is built from the
// choices made above these buttons, so what is hidden was never written into it.
import { useCallback, useState } from "react";

import { renderReviewPng } from "../lib/reviewImage";
import { shareImage } from "../lib/share";
import { reviewFileName, type ReviewModel } from "../lib/yearReview";
import ReviewPrint, { canPrint } from "./ReviewPrint";
import Toast from "./Toast";
import { Button, ErrorText } from "./ui";

export default function ReviewExport({ model }: { model: ReviewModel }) {
  const [printing, setPrinting] = useState<ReviewModel | null>(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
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
    <>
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
    </>
  );
}
