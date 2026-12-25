import { createContext, useContext } from "react";

import type { ExpenseRow } from "../api";

/** 069 "Add again" on desktop: the shell owns the add panel, so a screen asks it to open one filled
 *  in from `row`, in the row's own group. null outside the shell: no button. */
export type AddAgain = (groupId: number, row: ExpenseRow) => void;

const Context = createContext<AddAgain | null>(null);

export const AddAgainProvider = Context.Provider;
export const useAddAgain = () => useContext(Context);
