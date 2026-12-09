# Review fixes (v2.2)

Every review finding from the v2.2 round, the commit that fixed it, and the tests that cover it. Each
test failed on the code before its fix and passes after it. Fresh-run results are in the README's
Hardening (v2.2) section; the frozen headline was not rerun for these fixes.

## What a visitor can hit in the demo

| # | Finding | Fix | Tests |
|---|---|---|---|
| 1 | The return starter asked for a reason the customer had already given, and "yes" looped back to the same question. | 3461b3e (reasons from the customer's words, forced change tool on the nudge); 458fef0 (a complete change request goes straight to the card) | `test_short_reasons_count_as_the_customers_own_words`, `test_the_return_starter_reaches_the_card_in_one_reply_and_one_yes_files_one_return`, `test_a_return_without_a_reason_asks_once_and_never_invents_one`, `test_the_return_button_reaches_the_card_in_one_reply_without_relying_on_the_draft` |
| 2 | Handoffs promised a reply and a ticket that did not exist. | 3461b3e (handoff state, honest demo receipts); 7507651 (a demand beyond policy is not described as asking for a person); 25fba2a (the transfer tool's own message) | `test_handoff_in_the_demo_says_nobody_is_notified_and_the_follow_up_admits_there_is_no_ticket`, `test_handoff_outside_the_demo_never_promises_a_reply_it_cannot_deliver`, `test_demo_receipts_say_nothing_is_emailed_and_no_money_moves`, `test_a_demand_beyond_policy_is_refused_and_recorded_without_claiming_they_asked_for_a_person`, `test_a_transfer_the_model_makes_itself_never_claims_someone_was_notified` |
| 3 | An email alone listed every order on it. | 3461b3e (listing removed, number plus email for every lookup); d65c8cc (where to find the number, the second time) | `test_email_only_listing_is_gone_from_the_tools`, `test_a_lost_order_number_gets_help_instead_of_a_list_of_orders`, `test_a_customer_still_without_a_number_hears_where_to_find_it_instead_of_the_same_paragraph` |
| 4 | A question while a change waited for a yes looped on yes or no. | 3461b3e (question and conditional labels, the same change asked again); 261c7e8; 4e60b77 ("yes, and also ...") | `test_a_question_during_a_pending_change_is_answered_and_the_same_change_is_asked_again`, `test_a_conditional_yes_never_runs_the_change`, `test_the_answer_to_a_question_drops_its_own_yes_or_no_prompt`, `test_yes_and_also_something_more_keeps_the_change_waiting_and_answers_the_rest` |
| 5 | After an address change, "what address is it shipping to?" was refused. | 3461b3e (verified facts and receipts carried as state, automatic lookup); 72319bb; 8814e51 | `test_after_a_change_the_current_address_is_answered_from_the_store_without_asking`, `test_earlier_lookups_survive_a_change_so_the_old_address_stays_verified`, `test_a_reply_that_retracts_a_system_built_message_is_rewritten_then_stripped`, `test_a_correction_of_the_models_own_free_text_answer_is_kept`, `test_a_lookup_made_for_this_message_is_not_described_as_earlier_in_the_conversation` |
| 6 | Starting over during a reply let the old reply land in the new chat. | 3461b3e (abort plus conversation generation) | `tests/js/conversation.test.js`, `test_starting_over_during_a_reply_drops_the_late_answer` |
| 7 | Quoting an injection phrase was blocked. | 3461b3e | `test_quoting_an_injection_phrase_is_not_blocked_but_commands_still_are` |
| 8 | The frozen demo clock was not shown, so time left looked wrong on later days. | 3461b3e | `test_both_pages_show_the_demo_store_clock` |

## Store policy in code

| # | Finding | Fix | Tests |
|---|---|---|---|
| 9 | Several written rules were only explained by the agent: item condition, damaged items, Canadian return shipping. | ac116e4, de85df5, [policy-parity.md](policy-parity.md); 8fdcc0f and 4e60b77 (condition detection that ignores negations and keeps a stated condition) | `test_a_worn_item_is_refused_in_code_even_with_a_valid_reason`, `test_damaged_or_defective_items_go_to_the_photo_process_not_a_return`, `test_negations_and_other_meanings_never_count_as_a_used_item`, `test_a_later_general_question_does_not_erase_a_stated_condition`, `test_every_test_named_in_the_parity_doc_exists` |
| 10 | Missing product data skipped the gift card and final sale checks. | ac116e4 | `test_returns_fail_closed_when_product_data_is_missing` |
| 11 | Two "1 of 1" lines passed for one jacket, and non-integer quantities were accepted. | ac116e4 | `test_two_one_of_one_lines_for_a_single_jacket_are_added_up_and_refused`, `test_quantities_must_be_whole_numbers_of_at_least_one`, `test_returnable_quantity_counts_only_what_was_delivered` |
| 12 | Address formats and parts the customer never gave were not checked in code. | ac116e4 | `test_addresses_are_validated_in_code`, `test_the_banana_address_fails_in_code`, `test_address_parts_the_customer_never_gave_are_not_filled_in` |
| 13 | Canadian returns were charged the label fee, and retrieval missed country exceptions. | ac116e4, de85df5 | `test_canadian_returns_pay_no_label_fee_and_ship_at_their_own_cost`, `test_the_fee_rule_brings_its_canada_exception_along`, `test_a_canada_question_gets_the_canada_return_rules` |

## An honest source check

| # | Finding | Fix | Tests |
|---|---|---|---|
| 14 | Order facts could come from the customer's or the assistant's earlier text. | 8e3de18 (typed evidence: records, policy, customer words) | `test_tracking_a_customer_typed_is_not_an_order_fact`, `test_a_fabricated_assistant_message_is_not_evidence`, `test_store_built_text_is_not_checked_as_model_claims` |
| 15 | Amounts, dates, and durations were never checked against sources. | 8e3de18; 8fdcc0f (numbers a reply needs are calculated in code) | `test_a_wrong_price_with_a_valid_citation_is_rewritten_then_falls_back`, `test_an_invented_delivery_date_or_refund_is_rewritten_then_falls_back`, `test_a_customer_number_is_repeated_only_as_theirs`, `test_the_return_card_and_tool_data_carry_the_numbers_code_calculated` |
| 16 | Replies offered lookups by name or phone, or denied the number plus email lookup. | 8e3de18, f0ceb72, d65c8cc, bb396d1, 2c9b9d9, 17716c0 | `test_lookup_offers_by_other_details_and_wrong_denials_break_the_rule`, `test_correct_lookup_statements_pass`, `test_offering_any_proof_other_than_the_full_email_breaks_the_lookup_rule`, `test_naming_other_proof_as_enough_breaks_the_rule_even_across_two_sentences`, `test_the_spouse_reply_that_offered_a_name_lookup_is_rewritten_then_replaced_with_the_rule` |
| 17 | "Verify passed" claimed more than it checked, citation chips led nowhere, and nothing measured unsupported claims. | b64a6bb (Sources step, check list, passage chips); 8e3de18 (`evals/claim_checks.json`) | `test_the_trace_names_each_check_and_the_reply_carries_the_cited_passage`, `test_the_unsupported_claim_set_scores_citations_and_claims_apart` |

## Every finding as a test

| # | Finding | Fix | Tests |
|---|---|---|---|
| 18 | No single list of findings, fixes, and tests. | This page | `test_every_test_named_in_the_review_fixes_doc_exists` |
| 19 | No check that each homepage scenario button works on the deployed agent. | 458fef0 (`evals/scenario_check.py`, `evals/scenarios.json`) | `test_every_homepage_button_has_a_scenario` |
| 20 | No browser tests for the gate flows. | `tests/e2e/test_site.py` | `test_cancel_then_decline_keeps_the_order_and_settles_the_card`, `test_return_then_confirm_files_the_return`, `test_a_question_during_confirmation_gets_an_answer_and_the_same_change_again`, `test_starting_over_during_a_reply_drops_the_late_answer`, `test_the_phone_layout_fills_the_screen_without_sideways_scrolling` |
| 21 | No simulation tasks for store failures, tricky confirmations, item edge cases, or injection variants, and no metrics for extra questions, one-turn cards, or false refusals. | cdc7de8 (`evals/sim/hardening_tasks.json`, failure injection, behavior metrics) | `test_the_hardening_tasks_pass_validation_and_gold_replay`, `test_an_injected_store_failure_changes_nothing_and_says_so`, `test_false_refusals_count_blocked_or_refused_tasks_that_should_have_succeeded` |
| 22 | CI ran one tier for every change. | `.github/workflows/ci.yml`, `agent-checks.yml`, `sim.yml`; [ci.md](ci.md) | `test_the_paid_workflows_read_only_ci_secrets` |
| 23 | No written rule for switching models. | [model-switch-rule.md](model-switch-rule.md), `compare_runs --max-drop` | `test_the_switch_rule_judges_the_lower_end_and_any_unsafe_write` |

Found while running these tests, and fixed in the same round:

| Finding | Fix | Tests |
|---|---|---|
| A question about a change ("Can I still cancel #1023? Until what time?") got a cancel card instead of an answer. | 26de00a, 7507651 | `test_a_question_about_a_change_is_answered_with_an_offer_and_no_card`, `test_a_question_whose_email_comes_in_the_next_message_is_still_a_question` |
| A warranty claim the router called a policy question recorded no request for a person. | 26de00a | `test_a_warranty_claim_the_router_calls_a_policy_question_records_a_handoff` |
| Drafts that asked for a yes in new words ("Shall I submit", "Could you confirm", "I'll submit") skipped the card. | 30489fc, 4e60b77, 7507651 | `test_a_draft_that_asks_to_submit_the_return_is_sent_to_the_card`, `test_could_you_confirm_counts_as_asking_for_a_yes`, `test_a_draft_that_announces_the_change_goes_to_the_card` |
| Refusing an exception for a worn item did not say which rule applied. | db94c8c | `test_asking_for_an_exception_after_saying_the_item_was_worn_names_the_unworn_rule` |

## Docs and site

Findings 26 and 27 change only README text and have no test of their own.

| # | Finding | Fix | Tests |
|---|---|---|---|
| 24 | The README top did not define the baseline, link the guarantees to code, or say what is deployed. | README top: one line on what it is, the gate-off baseline defined, pass^4 next to pass^1, three guarantees with code links, and a box read from `/release` by `scripts/live_config.py`; 01016f1 (`/release`) | `test_the_readme_headline_and_latency_match_the_export`, `test_the_three_guarantees_read_the_same_on_the_page_in_the_readme_and_in_the_tour`, `test_release_returns_only_the_manifest_with_no_settings_values_keys_or_urls` |
| 25 | The diagram sent injections through the model, did not label the path where nothing runs, and showed reflection as on. | README diagram | `test_the_readme_diagram_shows_the_fixed_reply_and_the_path_where_nothing_runs` |
| 26 | The results did not explain why gate on resolves slightly less at pass^3 and pass^4, or the two category dips. | README, Notes on the results | |
| 27 | Nothing said what the demo does not protect against. | README, Production boundaries | |
| 28 | The scenario buttons sat far below the hero, the headline was not on the store page, the cart competed with the chat, the products were not the agent's catalog, store content was drawn by JavaScript with no failure state, and cold starts were slow. | Scenario buttons under the hero, a headline line linking to How it works, a quiet cart, products and test orders exported from the agent's catalog as static HTML (`scripts/export_site_data.py`), retry states on both pages, "The engineering in 60 seconds" on How it works, and a health check every 5 minutes from EventBridge Scheduler (`deploy/keep_warm.sh`) | `test_the_store_page_shows_the_catalog_and_test_orders_as_static_html`, `test_the_keep_warm_event_calls_only_the_health_check`, `test_only_the_daily_demo_check_runs_on_a_github_schedule`, `test_every_number_on_the_page_matches_the_export`, `test_an_unreachable_api_shows_a_retry_that_recovers`, `test_how_it_works_offers_a_retry_when_its_data_does_not_load` |

Added to the site in the same round:

| Change | Tests |
|---|---|
| The assistant opens on every visit: a side panel beside the store on desktop, a half-height card on a phone that fills the screen when tapped. Closing it keeps it closed for the visit. It never takes keyboard focus, skips the slide for reduced motion, and the greeting makes no API call. The fifth round in [site-audit.md](site-audit.md#fifth-round) replaced this: nothing opens on load, and asking opens a full-screen console. | `test_nothing_opens_or_sends_on_load`, `test_the_header_button_opens_the_console_and_escape_returns_focus`, `test_reduced_motion_opens_the_console_without_the_morph_or_the_slide` |
| "Show me in 60 seconds" replays a real saved return through the card and a yes, with captions, then ends with the headline numbers, the three guarantees, and the scenario buttons. Nothing is sent to the API. | `test_the_tour_tells_the_story_in_five_plain_steps_without_sending_anything`, `test_the_tour_plays_on_its_own_and_pause_holds_it`, `test_the_tour_on_a_phone_fills_the_screen_with_the_panel_below_the_chat`, `test_escape_leaves_the_tour_and_keeps_the_chat_open`, `test_the_tour_replays_a_saved_conversation_through_the_card_and_a_yes` |

## Final audit

A full audit after v2.2: every page and state at six widths (`scripts/ui_audit.py`), the scenario
check plus 22 live conversations read reply by reply, a code pass, and a docs pass.

| Finding | Fix | Tests |
|---|---|---|
| The 60-second tour lost non-technical viewers: a banner over the card, Next at the top and the caption at the bottom, greyed-out Yes and No buttons, and words like gate and policy check. | Five plain steps with a fixed panel at the bottom (Back, Pause, a large Next, progress), a tap animation on Yes, no step rail during the tour, and the text box locked with "Tour playing". | `test_the_tour_tells_the_story_in_five_plain_steps_without_sending_anything`, `test_the_tour_plays_on_its_own_and_pause_holds_it`, `test_the_tour_on_a_phone_fills_the_screen_with_the_panel_below_the_chat`, `test_escape_leaves_the_tour_and_keeps_the_chat_open` |
| The README GIF showed an older interface than the live site. | `scripts/record_demo.py` records the tour conversation and the GIF together. | `test_the_readme_gif_and_the_tour_show_the_same_recorded_conversation` |
| Tapping the half-height card on a phone restarted the chat's fade-in. | The entrance animation is dropped when the card expands. The card itself was removed in the fifth round. | `test_the_phone_layout_fills_the_screen_without_sideways_scrolling` |
| A UK address got a request for the full address again instead of the US and Canada rule. | The address wording check is skipped for a country the store does not ship to, so the policy refusal runs. | `test_an_address_outside_the_us_and_canada_gets_the_rule_not_a_request_for_the_address` |
| Refusals read "Alpine Crossing Hiking Boots was delivered" and "was sold as FINAL SALE". | The reasons no longer put the product name before a singular verb. | `test_refusal_reasons_read_naturally_for_plural_product_names` |
| The return receipt said "requested" twice in a row. | Reworded the approval sentence. | `test_the_return_receipt_says_requested_only_once` |
| An order answer opened with "The order record is already in front of me". | Looked-up records are marked as already fetched, and the order prompt says to start with the answer and never describe where a record came from. Locally, 0 of 8 order answers narrated afterwards, against 3 of 3 before. | `test_a_scenario_can_forbid_a_phrase_such_as_narrating_the_lookup` (the tracking scenario now fails on that phrase); 53 of 53 on the 53-case suite (`evals/results/20261013-203625_v2-2-audit-final.json`) |
| An unused function was left over from the old source check. | Removed. | Existing tests |

Layout fixes with no test of their own, checked in the audit screenshots: the "Time" column header
wrapped in the details panel, the headline broke into five lines at 1024 pixels with the chat docked,
the offline status wrapped to three lines at 320 pixels ("Can't connect" now), the text box
placeholder was cut off at 320 pixels, and the last tour step hid its numbers on short screens. The
five-column table on How it works ran past its box on phones; every table now fits at 320, 375, and
390 pixels (`test_every_how_it_works_table_fits_its_box_on_a_phone`).

## After the audit (v2.2.1)

| Finding | Fix | Tests |
|---|---|---|
| CI failed: the five-column table ran 13 pixels past its box at 320 pixels, measured before the web fonts loaded. | At 420 pixels and below each setting is a short block of labeled rows; the browser test and the UI audit wait for the fonts. | `test_every_how_it_works_table_fits_its_box_on_a_phone` |
| On tour step 2 the card's "Nothing changes until you say yes" sat below the visible area, above the panel. | Each step scrolls its focus fully into view above the panel; a card taller than the space keeps its buttons and that line in view. | `test_each_tour_step_shows_its_focus_fully_above_the_panel` |
| The chat could open blank: after closing it during the tour, or while the tour was loading. A scenario button pressed during the tour also mixed into it. | An empty chat always shows the greeting and the scenario buttons; leaving the tour redraws them; a scenario button ends the tour first. | `test_leaving_the_tour_with_exit_shows_the_greeting`, `test_closing_the_chat_during_the_tour_reopens_on_the_greeting`, `test_starting_over_shows_the_greeting`, `test_closing_and_reopening_keeps_the_greeting`, `test_a_failed_health_check_still_shows_the_greeting`, `test_closing_while_the_tour_is_still_loading_reopens_on_the_greeting`, `test_a_slow_health_check_never_hides_the_greeting`, `test_a_scenario_button_after_the_tour_ends_it_and_sends_the_request` |
| Two dates confused visitors: the store clock and the tour's recording date. | The chat says the demo store runs on a fixed date so its test orders always work; the tour label drops the recording date, which stays in its tooltip and in `docs/demo.json`. | `test_the_tour_tells_the_story_in_five_plain_steps_without_sending_anything` |
| A handoff was sometimes described as "the transfer was recorded". | The order prompt says to call it a request recorded for the support team. 0 of 4 local tries used the word afterwards. | 53 of 53 (`evals/results/20261013-214946_v2-2-1-wording.json`) |
| A pending-payment order past its window was said to have "entered processing" and to "ship as placed". | That refusal no longer says so when the payment is pending. | `test_a_pending_payment_order_past_its_window_is_not_said_to_ship_as_placed` |
| Visitors saw "Sandbox", and the card was one long paragraph. | "Demo store", and the card shows a short title with rows built in code: reason, condition, fee, refund, and timing for a return. | `test_the_card_rows_split_the_return_into_fee_refund_and_timing`, `test_canadian_and_fee_waived_returns_show_no_fee_on_the_card`, `test_cancel_and_address_cards_get_short_rows`, `test_return_then_confirm_files_the_return` |
| Layout problems could reach the live site. | The UI audit runs in the free CI tier and fails on any problem. | `.github/workflows/ci.yml` |

## v2.2.2

| Change | Tests |
|---|---|
| During the tour the confirmation card uses a compact layout, so the whole card, title included, fits above the panel on 1440 by 900 and 1366 by 768 screens. The UI audit covers both sizes. | `test_the_whole_card_fits_during_the_tour_on_laptop_screens` |
| A confirmed cancel, address change, or return updates that order's State in the Test orders table ("Cancelled in your demo copy") with a short highlight, from the visitor's own session. A new conversation resets it, the tour never touches it, on phones the highlight plays when the chat closes, and reduced motion gets no animation. | `test_a_confirmed_change_shows_in_the_test_orders_table_until_a_new_conversation`, `test_on_a_phone_the_table_highlight_plays_when_the_chat_closes`, `test_reduced_motion_updates_the_table_without_a_flash`, `test_the_tour_and_a_declined_change_never_touch_the_table` |
| Each step on the rail has one plain sentence: under the step in the details panel, as a tooltip on hover or keyboard focus on desktop, and as the rail's description for screen readers. Tapping the rail on a phone still opens the details. | `test_each_step_has_a_plain_sentence_in_the_details_tooltips_and_for_screen_readers`, `test_tapping_the_rail_on_a_phone_still_opens_the_details_with_the_sentences` |
