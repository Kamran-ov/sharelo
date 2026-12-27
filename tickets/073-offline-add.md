---
id: 073
title: Add expenses without internet
status: in-review
risk: normal
depends_on: [072]
pr: 115
---

## Goal
On a train, abroad or in a basement shop there is often no connection, and that is when expenses are made. Adding must
work offline and arrive once, without surprises.

## Scope
1. **Add expense works offline** in groups opened before on this device: members, categories and shop memory are kept
   locally. Saved entries wait on the device.
2. Waiting expenses are shown in the list marked "Waiting to send" and can be edited or deleted. Balances and Insights
   show the last known numbers with "as of <time>"; waiting entries are not counted in them.
3. **Sending** happens when the connection is back and the app is open. Browsers do not reliably send in the
   background (iPhone does not), so the app says "Open Sharelo when you are online" instead of promising it.
4. **Never twice**: each entry has its own id made on the device; the server accepts an id once.
5. **Refused by the server** (left the group, member removed): the entry stays with the reason and the choice to fix or
   delete. Never dropped silently.
6. Foreign currency: converted by the server when it arrives, at the rate of the expense date.
7. Offline: adding and reading what was already loaded. Editing old expenses, settling and importing say that they need
   internet.
8. Signing out with entries waiting asks first. Local data is removed at sign-out.

## Acceptance
- Offline: add 3, close and reopen the app, go online -> exactly 3 on the server (e2e, KEY).
- The connection drops after the server saved but before the answer: still one expense (e2e or pytest, KEY).
- Removed from the group while offline: the entry stays with a reason (e2e).
- After sign-out, no expense data is left in browser storage (e2e, KEY).
- Phone screenshots light/dark: offline form, waiting list, refused entry.
