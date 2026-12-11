import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";

import { signOut } from "../lib/push";

/** Desktop Sign out (055, moved to the sidebar by 059): forgets this device's push subscription
 *  first (033), so the next person on this computer gets none of ours; then back to sign-in. */
export function useSignOut() {
  const qc = useQueryClient();
  const navigate = useNavigate();
  return useMutation({
    mutationFn: signOut,
    onSuccess: () => {
      qc.clear();
      navigate("/login", { replace: true });
    },
  });
}
