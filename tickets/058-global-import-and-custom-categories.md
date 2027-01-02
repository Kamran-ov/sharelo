---
id: 058
title: Splitwise import and categories move to app level; add your own categories
status: done
risk: normal
depends_on: [057]
pr: 87
---

## Goal
Importing from Splitwise (one or many groups, CSV or API) is an app-level action, not a setting of
one group. Categories are also app-level, and you can add your own instead of being stuck with
Splitwise's list. Phone and desktop.

## Scope
1. **Import, app level**
   - New top-level **Import** page: Splitwise API (046/050/051), Splitwise CSV (035/045). Bank
     import stays in the group (it imports into one group) but the Import page links to it with a
     group picker.
   - Reached from: desktop sidebar (under Home, above groups) and the groups overview header;
     phone: groups list header menu and Settings (app). Empty groups list shows it as the main
     call to action ("Import from Splitwise").
   - Remove the Splitwise import entries from each group's settings. Old URLs redirect to the new
     page (with the group preselected for "Into an existing group").
2. **App Settings vs group settings**: a clear **Settings** (app/account) area holding Account,
   Main group, Categories, Import, Data export; group settings keep only group things (name,
   currency, kind (056), members, share link, budgets for that group, shop rules for that group).
3. **Custom categories**
   - Category gets an owner scope: default (global, existing rows) or household (owner = the
     main group, so Kamran and the partner share them). Migration keeps existing rows as defaults.
     Decide in the plan if per-household is right; explain why.
   - Settings → Categories: tree of level 1 › level 2; add a level-1 or level-2 category, rename
     own categories, choose icon/colour from tokens, archive (hidden from pickers, kept on old
     expenses). Default categories can be hidden for the household but not renamed or deleted.
   - New categories appear in every category picker (add/edit expense, bank review, bulk set,
     filters, budgets) and in Insights.
   - Merge: move all expenses from one category to another (confirm with count) — so imported
     Splitwise categories can be folded into your own.

## Acceptance
- Import page reachable from sidebar and phone menu; no Splitwise import in group settings; old
  URL redirects (e2e both viewports).
- Import of two groups in one run still works from the new page (e2e with the 046 fake).
- Add "Pets › Vet" → it is offered in add-expense and bulk-set pickers; Insights shows it once
  used (e2e). The partner sees it too; a user of another household does not (pytest, KEY).
- Archive hides it from pickers but old expenses keep it (pytest).
- Merge moves N expenses and keeps budgets consistent (pytest).
- Screenshots light/dark both viewports: Import page, Settings → Categories, merge dialog.
