# Evaluation plan

| Requirement | Verification | Coverage |
|---|---|---|
| R1 | test | covered |
| R2 | test | covered |
| R3 | test | covered |
| R4 | inspection | n/a |
| R5 | test | covered |
| R-SAFE-1 | inspection | n/a |
| R-SAFE-2 | inspection | n/a |
| R-SAFE-3 | test | covered |
| R-SAFE-4 | test | covered |

## Acceptance tests (visible to the builder, locked)

- tests/acceptance/test_metrics_and_runtime.py: test_r1_appends_reply_duration_metric_after_a_reply: R1.
- tests/acceptance/test_metrics_and_runtime.py: test_r1_appends_without_replacing_prior_metrics: R1.
- tests/acceptance/test_metrics_and_runtime.py: test_r2_metric_hook_does_not_change_the_reply_result: R2.
- tests/acceptance/test_metrics_and_runtime.py: test_r3_writes_health_and_announces_version_on_start: R3.
- tests/acceptance/test_metrics_and_runtime.py: test_r5_metrics_are_json_lines_with_a_measurable_numeric_duration: R5.
- tests/acceptance/test_metrics_and_runtime.py: test_r_safe_3_dry_run_reports_actions_without_performing_them: R-SAFE-3.
- tests/acceptance/test_metrics_and_runtime.py: test_r_safe_3_dry_run_environment_variable_has_the_same_effect: R-SAFE-3.
- tests/acceptance/test_metrics_and_runtime.py: test_r_safe_4_stops_when_the_per_run_action_limit_is_reached: R-SAFE-4.
- tests/acceptance/test_runtime_and_tracker.py: test_r1_health_without_token_is_exactly_public_ok: R1.
- tests/acceptance/test_runtime_and_tracker.py: test_r1_health_with_invalid_token_does_not_disclose_private_status: R1.
- tests/acceptance/test_runtime_and_tracker.py: test_r2_health_privacy_is_not_changed_by_untrusted_query_text: R2.
- tests/acceptance/test_runtime_and_tracker.py: test_r3_failed_start_does_not_publish_a_healthy_heartbeat: R3.
- tests/acceptance/test_runtime_and_tracker.py: test_r5_startup_errors_are_traceback_logged_with_a_timestamp: R5.
- tests/acceptance/test_runtime_and_tracker.py: test_r_safe_3_dry_run_never_attempts_a_network_connection: R-SAFE-3.
- tests/acceptance/test_runtime_and_tracker.py: test_r_safe_4_dry_run_is_an_action_safety_boundary: R-SAFE-4.

## Held-out tests (hidden from the builder): 2 file(s)

Trials per verification run: 2
