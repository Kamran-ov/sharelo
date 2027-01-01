// Ticket 081: a trip's dates and budgets in one form: a sheet on the phone, a panel on the desktop.
import type { FormEvent } from "react";

import type { GroupDetail } from "../api";
import { useTripForm } from "../pages/useTrip";
import type { Trip } from "../lib/trip";
import { NeedsInternet, useNeedsInternet } from "./Offline";
import TripFields from "./TripFields";
import { Button, ErrorText } from "./ui";
import { Frame } from "./Waiting";

export default function TripForm({ group, trip, onClose }: { group: GroupDetail; trip: Trip; onClose: () => void }) {
  const form = useTripForm(group, trip, onClose);
  const blocked = useNeedsInternet() !== null;
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!form.saving && !blocked) void form.save();
  };
  return (
    <Frame title="Trip dates and budget" onClose={onClose}>
      <form onSubmit={submit} className="space-y-4" data-testid="trip-form">
        <NeedsInternet what="Changing the trip" />
        <TripFields form={form.fields} currency={group.currency} />
        {form.error && <ErrorText>{form.error}</ErrorText>}
        <Button type="submit" variant="primary" className="w-full" disabled={form.saving || blocked}>
          Save
        </Button>
      </form>
    </Frame>
  );
}
