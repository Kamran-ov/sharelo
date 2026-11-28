// Opt in to React Router v7 behaviour now (ticket 026); every router in src/ and tests passes
// this, which guard/router-future.test.ts enforces.
export const ROUTER_FUTURE = { v7_startTransition: true, v7_relativeSplatPath: true } as const;
