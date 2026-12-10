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
- **052** = `make e2e` on 0720ba6 (143 passed) with `make e2e-one` re-shoots of every file that
  was not a token/port difference, until it was byte-identical to the baseline or the control or
  showed the same few anti-aliased pixels on every re-shoot; then a last full `make e2e` on the
  final head da3b696 (143 passed) and one more re-shoot of its only load-timing file
  (`029/InsightsCategory-budget-dark.png`, now byte-identical). The table is that final state.
  Files that differ run to run (e.g. `012/test_only_me…`: 12 corner pixels, max 20/255, in three
  re-shoots on 0720ba6, byte-identical in the da3b696 run) move between the classes below
  from run to run, never into a layout change.

Every file that differed from the baseline in the first 052 run (33) or the final one, with its
final result:

| File | In the first run's 33 | Final result (final head da3b696: full `make e2e` 143 passed, then the one load-timing file re-shot) |
|---|---|---|
| `011/test_login_as_fixture_user_shows_home_with_main_badge.png` | yes | byte-identical to the develop baseline |
| `011/test_no_horizontal_scroll_at_390.png` | yes | random share token in the Share link box (diff box 291x33+50+267) |
| `012/test_all_other_makes_b_owe_the_full_amount.png` | yes | byte-identical to the develop control run (develop itself differs run to run) |
| `012/test_default_personal_is_honoured_by_the_same_three_actions.png` | yes | byte-identical to the develop baseline |
| `012/test_default_removed_falls_back_to_half.png` | yes | byte-identical to the develop control run (develop itself differs run to run) |
| `012/test_two_field_expense_pizza_split_half_and_balances_b_owes_2105.png` | yes | byte-identical to the develop baseline |
| `012/test_undo_after_save_removes_row_and_balance_change.png` | yes | byte-identical to the develop control run (develop itself differs run to run) |
| `014/test_edit_amount_keeps_existing_expense_amount.png` |  | max channel difference 2/255 (rasterisation noise, invisible; diff box 18x211+20+260; stable across runs) |
| `014/test_run_daily_expense_shows_repeat_icon_and_next_date_moves-list.png` | yes | max channel difference 2/255 (rasterisation noise, invisible; diff box 350x233+20+238; stable across runs) |
| `015/test_unknown_api_path_is_not_the_spa_shell_e2e.png` | yes | byte-identical to the develop baseline |
| `017/test_add_person_and_split_before_they_join-add-person.png` | yes | random share token in the Share link box (diff box 291x33+49+267) |
| `017/test_add_person_and_split_before_they_join.png` | yes | byte-identical to the develop baseline |
| `017/test_fresh_browser_claims_janet_and_second_browser_no_longer_sees_her-claimed.png` | yes | random share token in the Share link box (diff box 292x32+48+292) |
| `017/test_guest_banner_then_register_keeps_member-guest-banner.png` | yes | byte-identical to the develop control run (develop itself differs run to run) |
| `017/test_guest_banner_then_register_keeps_member-guest-to-account.png` | yes | random share token in the Share link box (diff box 291x30+49+397) |
| `023/balances-dark.png` | yes | max channel difference 1/255 (rasterisation noise, invisible; diff box 3x178+20+258; stable across runs) |
| `023/balances-light.png` | yes | max channel difference 2/255 (rasterisation noise, invisible; diff box 3x178+20+258; stable across runs) |
| `023/expenses-light.png` | yes | byte-identical to the develop control run (develop itself differs run to run) |
| `023/recurring-dark.png` | yes | byte-identical to the develop baseline |
| `023/recurring-light.png` |  | byte-identical to the develop control run (develop itself differs run to run) |
| `023/settings-dark.png` | yes | random share token in the Share link box (diff box 288x33+49+267) |
| `023/settings-light.png` | yes | random share token in the Share link box (diff box 287x32+50+267) |
| `023/test_expenses_hero_shows_overall_balance_and_counterparts-creditor.png` |  | byte-identical to the develop control run (develop itself differs run to run) |
| `023/test_expenses_hero_shows_overall_balance_and_counterparts-debtor.png` |  | byte-identical to the develop control run (develop itself differs run to run) |
| `023/test_tokens_override_reaches_every_page (dark)-expenses.png` | yes | byte-identical to the develop control run (develop itself differs run to run) |
| `023/test_tokens_override_reaches_every_page (light)-expenses.png` |  | byte-identical to the develop control run (develop itself differs run to run) |
| `024/test_settings_shows_deployed_version.png` | yes | byte-identical to the develop baseline |
| `028/settings-verify-banner.png` | yes | random share token in the Share link box (diff box 291x33+49+267) |
| `029/InsightsCategory-budget-dark.png` | yes | byte-identical to the develop baseline |
| `029/InsightsCategory-budget-light.png` | yes | byte-identical to the develop control run (develop itself differs run to run) |
| `030/test_second_upload_prefills_from_history-first-upload.png` | yes | max channel difference 1/255 (rasterisation noise, invisible; diff box 156x3+46+560; stable across runs) |
| `032/filter-sheet-dark.png` | yes | byte-identical to the develop control run (develop itself differs run to run) |
| `032/filter-sheet-light.png` | yes | byte-identical to the develop control run (develop itself differs run to run) |
| `032/search-light.png` | yes | max channel difference 1/255 (rasterisation noise, invisible; diff box 3x28+367+294; stable across runs) |
| `036/04-insights-my-spending.png` | yes | byte-identical to the develop baseline |
| `036/06-settings-add-person-note.png` | yes | random share token in the Share link box (diff box 288x33+49+267) |
| `044/test_long_shop_names_and_big_amounts_fit_390-recurring.png` | yes | byte-identical to the develop baseline |
| `044/test_long_shop_names_and_big_amounts_fit_390-settings.png` | yes | random share token in the Share link box (diff box 288x33+49+267) |
| `045/test_markers_assign_three_rows_and_store_them_without_the_marker-1-advanced-markers.png` |  | max channel difference 1/255 (rasterisation noise, invisible; diff box 316x6+37+613; stable across runs) |
| `050/test_second_and_third_imports_are_prematched_to_accounts-1-choose-account.png` |  | byte-identical to the develop control run (develop itself differs run to run) |

Classes: **byte-identical** (the re-shoot equals a `develop` run byte for byte); **share token / port**
(the diff box is exactly the Share link text: the token is random per reset, the port is the
worker's); **rasterisation noise** (a few pixels, max channel difference ≤ 20/255, on card
corners or edges; looked at side by side at 400–600 %, no position, size or text changes).
No file shows a layout change. The expense list and the expense sheet (the refactored surfaces)
appear in `012/*`, `023/expenses-*`, `023/add-sheet-*`, `044/*-expenses`, `044/*-edit-sheet`,
`032/*`, `036/02-add-expense-four-fields`: all byte-identical to the baseline or the control in the final state.
