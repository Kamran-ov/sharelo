# Ticket 089: the 50 slowest backend tests, before and after

Measured on CI, set-up apart from the rest. Seconds.

## Before

develop at 3978461, AMD EPYC 7763, run 52753473636, job `base-again` (the 37 `serial` tests did not run there).

| Seconds | of it set-up | The 50 slowest |
|---|---|---|
| 53.1 | 0.2 | `tests/test_home_privacy.py::test_a_payment_the_partner_tracks_in_her_own_group_stays_hers` |
| 52.2 | 0.0 | `tests/test_file_limits.py::test_xlsx_at_both_limits_is_read_in_bounded_memory` |
| 35.0 | 0.0 | `tests/test_budgets_import.py::test_a_large_import_of_old_rows_sends_nothing` |
| 26.4 | 0.2 | `tests/test_home_privacy.py::test_the_partner_herself_sees_her_trip` |
| 24.2 | 0.2 | `tests/test_home_privacy.py::test_a_group_only_the_partner_is_in_changes_nothing_and_is_never_named` |
| 22.2 | 0.5 | `tests/test_email_verification.py::test_migration_marks_existing_google_profiles_verified` |
| 20.3 | 0.5 | `tests/test_ledger_claim.py::test_migration_marks_existing_members_claimed` |
| 19.8 | 3.7 | `tests/test_verify_backup.py::test_the_newest_backup_is_taken_and_a_named_one_wins` |
| 17.4 | 0.3 | `tests/test_api_bad_params.py::test_bad_query_value_is_4xx_never_500[GET schema/ lang]` |
| 15.2 | 0.0 | `tests/test_deploy_scripts.py::test_backup_ping_that_hangs_is_bounded` |
| 14.7 | 0.5 | `tests/test_demo_backups.py::test_the_restore_check_is_ok_while_a_demo_is_open` |
| 13.9 | 0.0 | `tests/test_demo_rules.py::test_a_whole_year` |
| 13.1 | 3.8 | `tests/test_verify_backup.py::test_an_expense_missing_from_the_restored_copy_is_reported` |
| 12.6 | 3.8 | `tests/test_verify_backup.py::test_verify_db_override_is_used` |
| 12.5 | 12.0 | `tests/test_account_delete.py::test_delete_account_keeps_every_group_balance_per_member` |
| 12.5 | 3.8 | `tests/test_verify_backup.py::test_an_untouched_backup_is_ok_and_the_temporary_database_is_gone` |
| 12.5 | 3.8 | `tests/test_verify_backup.py::test_check_runs_with_exactly_the_needed_space` |
| 12.2 | 0.7 | `tests/test_receipt_backups.py::test_a_failed_erase_at_the_remote_is_done_the_next_night` |
| 12.2 | 11.8 | `tests/test_api_bad_params.py::test_bad_path_id_is_json_404[DELETE groups/{g}/shop-rules/{h}/ h]` |
| 12.1 | 11.7 | `tests/test_api_access.py::test_every_non_group_route_gives_a_guest_session_its_declared_status[DELETE account/own-names/{n}/]` |
| 11.8 | 11.5 | `tests/test_api_expenses.py::test_patch_date_on_foreign_exact_expense_without_splits_is_400` |
| 11.5 | 0.4 | `tests/test_pay.py::test_payment_details_are_in_no_answer_for_somebody_who_does_not_owe[GET schema/]` |
| 10.6 | 0.4 | `tests/test_receipt_backups.py::test_a_receipt_added_after_the_backup_is_not_an_error` |
| 10.3 | 0.1 | `tests/test_api_bank_formats.py::test_a_file_at_the_limit_is_read` |
| 10.1 | 0.6 | `tests/test_balances_one_state.py::test_backup_figures_are_before_or_after_a_write[add_expense]` |
| 10.1 | 0.7 | `tests/test_balances_one_state.py::test_backup_figures_are_before_or_after_a_write[delete_expense]` |
| 9.9 | 0.4 | `tests/test_exports.py::test_export_equals_the_list_for_every_sort` |
| 9.6 | 2.3 | `tests/test_verify_backup.py::test_a_killed_run_counts_as_failed` |
| 9.5 | 3.1 | `tests/test_verify_backup.py::test_a_leftover_temporary_database_is_replaced` |
| 9.5 | 0.6 | `tests/test_balances_one_state.py::test_backup_figures_are_before_or_after_a_write[delete_payment]` |
| 9.3 | 0.6 | `tests/test_balances_one_state.py::test_backup_figures_are_before_or_after_a_write[record_payment]` |
| 9.3 | 0.9 | `tests/test_backup_remote.py::test_a_receipt_copy_that_differs_fails_the_night_but_not_a_deploy` |
| 8.9 | 0.3 | `tests/test_exports.py::test_export_equals_the_list_for_every_filter` |
| 8.8 | 0.3 | `tests/test_look_ahead.py::test_a_save_between_two_reads_never_counts_twice` |
| 8.7 | 0.8 | `tests/test_backup_remote.py::test_a_damaged_older_copy_with_the_same_size_and_time_is_replaced` |
| 8.6 | 3.8 | `tests/test_verify_backup.py::test_a_cut_off_backup_is_failed_never_ok[True-half]` |
| 8.4 | 8.4 | `tests/test_e2e_workers.py::test_e2e_prepare_workers_clones_migrated_databases` |
| 8.4 | 3.8 | `tests/test_verify_backup.py::test_a_cut_off_backup_is_failed_never_ok[True-last byte]` |
| 8.2 | 0.5 | `tests/test_receipt_backups.py::test_the_check_reports_a_missing_receipt_file[the app's folder-changed]` |
| 8.0 | 3.7 | `tests/test_verify_backup.py::test_a_cut_off_backup_is_failed_never_ok[True-empty]` |
| 8.0 | 0.4 | `tests/test_receipt_backups.py::test_the_check_reports_a_missing_receipt_file[the backup-changed]` |
| 7.9 | 3.8 | `tests/test_verify_backup.py::test_check_refuses_when_disk_is_too_low` |
| 7.9 | 0.4 | `tests/test_receipt_backups.py::test_the_check_reports_a_missing_receipt_file[the backup-missing]` |
| 7.8 | 0.4 | `tests/test_receipt_backups.py::test_a_backup_with_all_its_files_is_ok` |
| 7.8 | 0.4 | `tests/test_receipt_backups.py::test_the_check_reports_a_missing_receipt_file[the app's folder-missing]` |
| 7.8 | 0.4 | `tests/test_receipt_backups.py::test_the_check_reports_a_missing_receipt_file[the backup-cut]` |
| 7.7 | 2.3 | `tests/test_verify_backup.py::test_changes_since_the_backup_are_listed_and_ok` |
| 7.7 | 0.3 | `tests/test_verify_backup.py::test_a_group_not_summing_to_zero_is_failed` |
| 7.7 | 0.4 | `tests/test_receipt_backups.py::test_the_check_reports_a_missing_receipt_file[the app's folder-cut]` |
| 7.6 | 3.7 | `tests/test_verify_backup.py::test_a_large_dump_raises_the_need` |

## After

f818590, run 52777912522: part 1 on an AMD EPYC 9V45, part 2 on an AMD EPYC 7763.

| Seconds | of it set-up | The 50 slowest |
|---|---|---|
| 19.7 | 0.2 | `tests/test_home_privacy.py::test_the_partner_sees_the_payment_she_tracks_in_her_own_group` |
| 19.5 | 0.1 | `tests/test_home_privacy.py::test_the_partner_herself_sees_her_trip` |
| 18.4 | 0.6 | `tests/test_receipt_backups.py::test_a_receipt_added_after_the_backup_is_not_an_error` |
| 17.1 | 0.1 | `tests/test_home_privacy.py::test_a_payment_the_partner_tracks_in_her_own_group_stays_hers` |
| 17.1 | 0.1 | `tests/test_home_privacy.py::test_a_group_only_the_partner_is_in_changes_nothing_and_is_never_named` |
| 15.3 | 4.2 | `tests/test_exports.py::test_ten_thousand_rows_in_time[xlsx]` |
| 14.8 | 0.4 | `tests/test_ledger_claim.py::test_migration_marks_existing_members_claimed` |
| 14.5 | 2.4 | `tests/test_verify_backup.py::test_the_newest_backup_is_taken_and_a_named_one_wins` |
| 13.7 | 0.3 | `tests/test_demo_backups.py::test_the_restore_check_is_ok_while_a_demo_is_open` |
| 13.2 | 0.4 | `tests/test_receipt_backups.py::test_the_check_reports_a_missing_receipt_file[the backup-missing]` |
| 13.2 | 0.6 | `tests/test_receipt_backups.py::test_the_check_reports_a_missing_receipt_file[the backup-changed]` |
| 13.1 | 0.6 | `tests/test_receipt_backups.py::test_the_check_reports_a_missing_receipt_file[the backup-cut]` |
| 13.0 | 0.6 | `tests/test_receipt_backups.py::test_the_check_reports_a_missing_receipt_file[the app's folder-changed]` |
| 12.9 | 0.6 | `tests/test_receipt_backups.py::test_the_check_reports_a_missing_receipt_file[the app's folder-cut]` |
| 12.9 | 0.6 | `tests/test_receipt_backups.py::test_the_check_reports_a_missing_receipt_file[the app's folder-missing]` |
| 12.6 | 0.5 | `tests/test_receipt_backups.py::test_a_backup_with_all_its_files_is_ok` |
| 12.4 | 0.6 | `tests/test_receipt_backups.py::test_a_backup_from_before_receipts_counts_as_none` |
| 12.3 | 0.5 | `tests/test_receipt_backups.py::test_a_failed_erase_at_the_remote_is_done_the_next_night` |
| 12.1 | 0.5 | `tests/test_bank_formats_migration.py::test_old_mapping_reads_the_same_rows_and_ids_after_the_migration` |
| 12.0 | 0.0 | `tests/test_api_bad_params.py::test_bad_query_value_is_4xx_never_500[GET schema/ lang]` |
| 11.5 | 0.2 | `tests/test_bank_formats_migration.py::test_0009_moves_formats_to_people_and_keeps_every_row` |
| 11.5 | 0.3 | `tests/test_bank_formats_migration.py::test_migrated_format_owner_change_still_flags_old_rows` |
| 11.4 | 0.4 | `tests/test_categories_archive.py::test_migration_0018_keeps_existing_categories_default` |
| 11.3 | 0.0 | `tests/test_parts.py::test_the_serial_tests_are_split_too` |
| 10.8 | 0.0 | `tests/test_demo_rules.py::test_a_whole_year` |
| 10.6 | 0.0 | `tests/test_api_schema.py::test_schema_generates_with_no_warnings` |
| 10.5 | 0.5 | `tests/test_receipt_backups.py::test_nothing_is_pruned_while_a_backup_has_no_figures` |
| 10.3 | 2.4 | `tests/test_verify_backup.py::test_an_expense_missing_from_the_restored_copy_is_reported` |
| 10.3 | 0.0 | `tests/test_parts.py::test_every_test_is_in_exactly_one_part` |
| 10.2 | 2.3 | `tests/test_verify_backup.py::test_a_killed_run_counts_as_failed` |
| 10.2 | 8.6 | `tests/test_e2e_workers.py::test_e2e_prepare_refuses_while_a_worker_database_has_sessions` |
| 9.5 | 0.0 | `tests/test_db.py::test_an_ordinary_test_after_a_transaction_test_finds_the_seeded_rows` |
| 9.4 | 0.0 | `tests/test_budgets_import.py::test_a_large_import_of_old_rows_sends_nothing` |
| 9.3 | 0.0 | `tests/test_deploy_scripts.py::test_backup_ping_that_hangs_is_bounded` |
| 9.2 | 0.3 | `tests/test_email_verification.py::test_migration_marks_existing_google_profiles_verified` |
| 9.1 | 2.5 | `tests/test_verify_backup.py::test_an_untouched_backup_is_ok_and_the_temporary_database_is_gone` |
| 9.0 | 0.5 | `tests/test_receipt_backups.py::test_a_copy_goes_only_when_no_kept_backup_names_it` |
| 9.0 | 8.7 | `tests/test_api_budgets.py::test_bodies_that_make_no_budget_and_one_that_does[2026-03-01]` |
| 8.9 | 2.4 | `tests/test_verify_backup.py::test_verify_db_override_is_used` |
| 8.7 | 2.4 | `tests/test_verify_backup.py::test_a_leftover_temporary_database_is_replaced` |
| 8.5 | 2.4 | `tests/test_verify_backup.py::test_check_runs_with_exactly_the_needed_space` |
| 8.4 | 0.0 | `tests/test_pay.py::test_payment_details_are_in_no_answer_for_somebody_who_does_not_owe[GET schema/]` |
| 8.4 | 8.3 | `tests/test_e2e_workers.py::test_e2e_prepare_workers_clones_migrated_databases` |
| 8.3 | 0.2 | `tests/test_verify_backup.py::test_a_group_not_summing_to_zero_is_failed` |
| 8.2 | 7.8 | `tests/test_account_export.py::test_export_contains_only_groups_i_belong_to[2026-01-01]` |
| 8.1 | 2.3 | `tests/test_verify_backup.py::test_changes_since_the_backup_are_listed_and_ok` |
| 8.1 | 0.2 | `tests/test_ledger_group_kind.py::test_migration_sets_kind_from_live_expense_span_and_main_groups_home` |
| 7.5 | 0.5 | `tests/test_receipt_backups.py::test_copies_go_to_the_remote_and_erased_ones_are_removed_by_name` |
| 7.3 | 7.3 | `tests/test_ledger_expenses.py::test_splits_sum_to_total` |
| 7.3 | 0.4 | `tests/test_look_ahead.py::test_a_save_between_two_reads_never_counts_twice` |
