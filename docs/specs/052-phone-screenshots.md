# 052 — phone screenshots vs develop

Result review round 1, point 3. Why not the committed PNGs: this cloud Chromium renders 114 of the
committed phone PNGs differently even on unchanged `develop`, so the reference is `develop` run in
the same session:

- **baseline** = `make e2e` on `develop` (975c760) before any 052 code, 132 passed;
- **control** = a second run on `develop` (a `git worktree` of origin/develop) of the specs that
  produce the differing files (`bank`, `budgets`, `claim`, `design`, `expenses`, `long-text`,
  `recurring`, `search`, `splitwise-api-import`; 54 passed). Against the baseline it already differs in
  27 of 101 PNGs — **`develop` differs from itself run to run** (load timing, scrollbar fade, share
  tokens);
- **052** = `make e2e` on 0720ba6 (143 passed), then `make e2e-one` re-shoots of every file that
  was not a token/port difference until it was byte-identical to the baseline or the control, or
  stable on re-shoot.

Every file that differed from the baseline in the first 052 run (33) or the final one, with its
final result:

| File | In the first run's 33 | Final result (head 0720ba6 after re-shoots) |
|---|---|---|
| `011/test_guest_joins_by_link_and_sees_name_in_settings.png` |  | worker port in the share URL (4100 vs 4101) |
| `011/test_login_as_fixture_user_shows_home_with_main_badge.png` | yes | byte-identical to the develop baseline |
| `011/test_no_horizontal_scroll_at_390.png` | yes | random share token in the Share link box (diff box 292x33+49+267) |
| `012/test_all_other_makes_b_owe_the_full_amount.png` | yes | byte-identical to the develop baseline |
| `012/test_default_personal_is_honoured_by_the_same_three_actions.png` | yes | byte-identical to the develop baseline |
| `012/test_default_removed_falls_back_to_half.png` | yes | byte-identical to the develop baseline |
| `012/test_only_me_shows_personal_and_leaves_balances_unchanged.png` |  | 12 pixels, max channel difference 20/255, all on rounded-corner anti-aliasing at x=33 (hero card bottom-left corner y 138–139, Import card corners y 152–153 and 194–195, search field corner y 208–209); the same 12 pixels after three re-shoots; side by side identical |
| `012/test_two_field_expense_pizza_split_half_and_balances_b_owes_2105.png` | yes | byte-identical to the develop baseline |
| `012/test_undo_after_save_removes_row_and_balance_change.png` | yes | byte-identical to the develop control run (develop itself differs run to run) |
| `014/test_run_daily_expense_shows_repeat_icon_and_next_date_moves-list.png` | yes | max channel difference 2/255 (rasterisation noise, invisible; diff box 18x211+20+260; same after re-shooting) |
| `015/test_unknown_api_path_is_not_the_spa_shell_e2e.png` | yes | byte-identical to the develop baseline |
| `017/test_add_person_and_split_before_they_join-add-person.png` | yes | random share token in the Share link box (diff box 291x33+49+267) |
| `017/test_add_person_and_split_before_they_join.png` | yes | max channel difference 2/255 (rasterisation noise, invisible; diff box 350x360+20+76; same after re-shooting) |
| `017/test_fresh_browser_claims_janet_and_second_browser_no_longer_sees_her-claimed.png` | yes | random share token in the Share link box (diff box 291x32+49+292) |
| `017/test_guest_banner_then_register_keeps_member-guest-banner.png` | yes | byte-identical to the develop baseline |
| `017/test_guest_banner_then_register_keeps_member-guest-to-account.png` | yes | random share token in the Share link box (diff box 291x32+49+397) |
| `021/test_review_three_rows_with_three_decisions_creates_two_expenses-before.png` |  | byte-identical to the develop control run (develop itself differs run to run) |
| `023/balances-dark.png` | yes | byte-identical to the develop baseline |
| `023/balances-light.png` | yes | byte-identical to the develop baseline |
| `023/expenses-dark.png` |  | byte-identical to the develop control run (develop itself differs run to run) |
| `023/expenses-light.png` | yes | byte-identical to the develop control run (develop itself differs run to run) |
| `023/recurring-dark.png` | yes | byte-identical to the develop baseline |
| `023/settings-dark.png` | yes | random share token in the Share link box (diff box 288x33+49+267) |
| `023/settings-light.png` | yes | random share token in the Share link box (diff box 284x32+49+267) |
| `023/test_expenses_hero_shows_overall_balance_and_counterparts-creditor.png` |  | byte-identical to the develop control run (develop itself differs run to run) |
| `023/test_tokens_override_reaches_every_page (dark)-expenses.png` | yes | byte-identical to the develop baseline |
| `023/test_tokens_override_reaches_every_page (light)-expenses.png` |  | byte-identical to the develop control run (develop itself differs run to run) |
| `024/test_settings_shows_deployed_version.png` | yes | byte-identical to the develop baseline |
| `028/settings-verify-banner.png` | yes | random share token in the Share link box (diff box 291x33+49+267) |
| `029/InsightsCategory-budget-dark.png` | yes | byte-identical to the develop baseline |
| `029/InsightsCategory-budget-light.png` | yes | byte-identical to the develop control run (develop itself differs run to run) |
| `030/test_second_upload_prefills_from_history-first-upload.png` | yes | max channel difference 2/255 (rasterisation noise, invisible; diff box 195x3+32+312; same after re-shooting) |
| `032/filter-sheet-dark.png` | yes | byte-identical to the develop control run (develop itself differs run to run) |
| `032/filter-sheet-light.png` | yes | byte-identical to the develop control run (develop itself differs run to run) |
| `032/search-light.png` | yes | byte-identical to the develop baseline |
| `036/04-insights-my-spending.png` | yes | byte-identical to the develop baseline |
| `036/06-settings-add-person-note.png` | yes | random share token in the Share link box (diff box 288x32+49+267) |
| `044/test_long_shop_names_and_big_amounts_fit_390-recurring.png` | yes | byte-identical to the develop baseline |
| `044/test_long_shop_names_and_big_amounts_fit_390-settings.png` | yes | random share token in the Share link box (diff box 291x33+49+267) |
| `046/test_connect_choose_match_preview_import_summary-3-match.png` |  | max channel difference 2/255 (rasterisation noise, invisible; diff box 3x7+20+416; same after re-shooting) |

Classes: **byte-identical** (the re-shoot equals a `develop` run byte for byte); **share token / port**
(the diff box is exactly the Share link text: the token is random per reset, the port is the
worker's); **rasterisation noise** (a few pixels, max channel difference ≤ 20/255, on card
corners or edges; looked at side by side at 400–600 %, no position, size or text changes).
No file shows a layout change. The expense list and the expense sheet (the refactored surfaces)
appear in `012/*`, `023/expenses-*`, `023/add-sheet-*`, `044/*-expenses`, `044/*-edit-sheet`,
`032/*`, `036/02-add-expense-four-fields`: all byte-identical to the baseline or the control except
`012/test_only_me…` (the 12 corner pixels above, checked side by side).
