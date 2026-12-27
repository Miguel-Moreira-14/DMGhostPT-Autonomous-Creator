import json
import unittest

from observer import (
    build_ocr_request,
    detect_hud_signals,
    extract_ocr_words,
    is_menu_or_map_screen,
    hud_trigger_result,
    has_confirmed_elimination_card,
    normalize_hud_text,
    parse_qwen_response,
    prepare_qwen_images,
    should_retry_with_larger_context,
    default_config,
    load_config,
    persist_candidate_images,
    request_aitum_clip,
    version_at_least,
    auto_save_enabled,
    queue_clip_batch,
    clip_batch_is_ready,
    should_collect_hud_candidate,
    ordinal_kill_number,
    finalize_candidate,
    capture_ocr,
    validate_obs_source,
    read_recording_control,
    log_ocr_debug_sample,
    log_full_mode_live_event,
    individual_kill_signature,
    should_split_active_kill_candidate,
    set_candidate_kill_timestamp,
    set_aitum_backtrack_state,
    save_kill_sequence,
    should_retry_with_more_output_tokens,
    ollama_timeout_seconds,
    media_input_position_seconds,
)


def raw_response(payload, done_reason="stop"):
    return {
        "done_reason": done_reason,
        "message": {"content": json.dumps(payload, ensure_ascii=False)},
    }


class RealtimeObserverTests(unittest.TestCase):
    def test_set_aitum_backtrack_state_starts_and_verifies_buffer(self):
        class FakeAitum:
            def __init__(self):
                self.backtrack = False
                self.started = 0
                self.stopped = 0

            def get_aitum_status(self, width, height):
                return {"success": True, "backtrack": self.backtrack}

            def start_aitum_backtrack(self, width, height):
                self.started += 1
                self.backtrack = True
                return {"success": True}

            def stop_aitum_backtrack(self, width, height):
                self.stopped += 1
                self.backtrack = False
                return {"success": True}

        obs = FakeAitum()
        config = {"aitum": {"canvas_width": 1080, "canvas_height": 1920}}
        self.assertTrue(set_aitum_backtrack_state(obs, config, True, 0.1, 0.01))
        self.assertEqual(obs.started, 1)
        self.assertEqual(obs.stopped, 0)

    def test_set_aitum_backtrack_state_stops_and_verifies_buffer(self):
        class FakeAitum:
            def __init__(self):
                self.backtrack = True
                self.started = 0
                self.stopped = 0

            def get_aitum_status(self, width, height):
                return {"success": True, "backtrack": self.backtrack}

            def start_aitum_backtrack(self, width, height):
                self.started += 1
                self.backtrack = True
                return {"success": True}

            def stop_aitum_backtrack(self, width, height):
                self.stopped += 1
                self.backtrack = False
                return {"success": True}

        obs = FakeAitum()
        config = {"aitum": {"canvas_width": 1080, "canvas_height": 1920}}
        self.assertFalse(set_aitum_backtrack_state(obs, config, False, 0.1, 0.01))
        self.assertEqual(obs.started, 0)
        self.assertEqual(obs.stopped, 1)

    def test_set_aitum_backtrack_state_does_not_send_duplicate_start(self):
        class FakeAitum:
            def __init__(self):
                self.backtrack = True
                self.started = 0

            def get_aitum_status(self, width, height):
                return {"success": True, "backtrack": self.backtrack}

            def start_aitum_backtrack(self, width, height):
                self.started += 1
                return {"success": True}

            def stop_aitum_backtrack(self, width, height):
                return {"success": True}

        obs = FakeAitum()
        config = {"aitum": {"canvas_width": 1080, "canvas_height": 1920}}
        self.assertTrue(set_aitum_backtrack_state(obs, config, True, 0.1, 0.01))
        self.assertEqual(obs.started, 0)

    def test_set_aitum_backtrack_state_fails_when_output_does_not_change(self):
        class FakeAitum:
            def get_aitum_status(self, width, height):
                return {"success": True, "backtrack": False}

            def start_aitum_backtrack(self, width, height):
                return {"success": True}

            def stop_aitum_backtrack(self, width, height):
                return {"success": True}

        obs = FakeAitum()
        config = {"aitum": {"canvas_width": 1080, "canvas_height": 1920}}
        with self.assertRaisesRegex(RuntimeError, "não confirmou o Backtrack ativo"):
            set_aitum_backtrack_state(obs, config, True, 0.1, 0.01)

    def test_full_match_mode_logs_kill_signal_for_post_match_analysis_without_live_qwen(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch

        candidate = {
            "event_id": "EVT-FULL-MODE-KILL",
            "observed_at": "2026-12-09T14:00:00+00:00",
            "elapsed_seconds": 18.0,
            "ocr_text": "3RD KILL",
            "signals": ["ordinal_kill"],
        }
        with tempfile.TemporaryDirectory() as folder:
            with patch("observer.emit_dashboard") as emit:
                log_full_mode_live_event(candidate, Path(folder))
            records = [
                json.loads(line)
                for line in (Path(folder) / "events.jsonl").read_text(encoding="utf-8").splitlines()
            ]
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["decision"], "deferred_to_match_analysis")
        self.assertEqual(records[0]["category"], "elimination")
        self.assertEqual(records[0]["recording_mode"], "full")
        emit.assert_called_once()

    def test_full_match_mode_keeps_downed_event_separate_from_kill(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch

        candidate = {
            "event_id": "EVT-FULL-MODE-DOWN",
            "observed_at": "2026-12-09T14:00:00+00:00",
            "elapsed_seconds": 18.0,
            "ocr_text": "ENEMY DOWNED",
            "signals": ["enemy_downed"],
        }
        with tempfile.TemporaryDirectory() as folder:
            with patch("observer.emit_dashboard") as emit:
                log_full_mode_live_event(candidate, Path(folder))
            record = json.loads(
                (Path(folder) / "events.jsonl").read_text(encoding="utf-8").splitlines()[0]
            )
        self.assertEqual(record["category"], "enemy_downed")
        self.assertEqual(record["decision"], "ignore")
        emit.assert_called_once()

    def test_downed_candidate_finalization_logs_in_both_save_modes(self):
        import tempfile
        from concurrent.futures import ThreadPoolExecutor
        from pathlib import Path

        for auto_save in (False, True):
            with self.subTest(auto_save=auto_save), tempfile.TemporaryDirectory() as folder:
                candidate = {
                    "event_id": "EVT-DOWNED-FINALIZE",
                    "observed_at": "2026-12-09T11:05:47+00:00",
                    "elapsed_seconds": 2.5,
                    "ocr_text": "ENEMY DOWNED",
                    "signals": ["enemy_downed"],
                }
                pending = []
                with ThreadPoolExecutor(max_workers=1) as executor:
                    finalize_candidate(
                        candidate,
                        executor,
                        default_config(),
                        pending,
                        1,
                        Path(folder),
                        auto_save,
                    )

                records = [
                    json.loads(line)
                    for line in (Path(folder) / "events.jsonl").read_text(encoding="utf-8").splitlines()
                ]
                self.assertEqual(len(records), 1)
                self.assertEqual(records[0]["decision"], "ignore")
                self.assertEqual(records[0]["auto_save_enabled"], auto_save)
                self.assertFalse(records[0]["clip_saved"])
                self.assertEqual(pending, [])

    def test_new_events_reset_ten_second_quiet_window_and_share_one_batch(self):
        first = {
            "event_id": "EVT-ONE",
            "observed_at": "2026-12-08T20:00:00+00:00",
            "signals": ["enemy_downed"],
            "decision_source": "hud_ocr",
            "ocr_text": "ENEMY DOWNED",
        }
        second = {
            "event_id": "EVT-TWO",
            "observed_at": "2026-12-08T20:00:07+00:00",
            "signals": ["double_kill"],
            "decision_source": "hud_ocr",
            "ocr_text": "DOUBLE KILL",
        }
        first_result = {
            "decision": "save_clip",
            "category": "enemy_downed",
            "event_summary": "Primeiro jogador derrubado.",
        }
        second_result = {
            "decision": "save_clip",
            "category": "double_kill",
            "event_summary": "Double Kill.",
        }

        batch, merged = queue_clip_batch(None, first, first_result, 10, now=100.0)
        self.assertFalse(merged)
        self.assertEqual(batch["due_at"], 110.0)
        self.assertEqual(batch["candidate"]["event_count"], 1)

        batch, merged = queue_clip_batch(batch, second, second_result, 10, now=107.0)
        self.assertTrue(merged)
        self.assertEqual(batch["due_at"], 117.0)
        self.assertEqual(batch["candidate"]["event_count"], 2)
        self.assertEqual(batch["candidate"]["event_ids"], ["EVT-ONE", "EVT-TWO"])
        self.assertEqual(
            batch["candidate"]["signals"],
            ["double_kill", "enemy_downed"],
        )
        self.assertEqual(len(batch["candidate"]["event_details"]), 2)

    def test_quiet_window_is_measured_from_last_detected_frame(self):
        candidate = {
            "event_id": "EVT-LATE-ANALYSIS",
            "signals": ["enemy_downed"],
            "last_seen_monotonic": 109.0,
        }
        result = {
            "decision": "save_clip",
            "category": "enemy_downed",
            "event_summary": "Derrube.",
        }
        batch, merged = queue_clip_batch(None, candidate, result, 10, now=112.0)
        self.assertFalse(merged)
        # Analysis finished at 112, but the HUD event was last seen at 109:
        # only the remaining seven seconds should be awaited.
        self.assertEqual(batch["due_at"], 119.0)

    def test_clip_batch_waits_for_active_or_unreviewed_candidate(self):
        batch = {
            "due_at": 110.0,
            "candidate": {"event_id": "EVT-ONE", "event_ids": ["EVT-ONE"]},
        }
        self.assertFalse(clip_batch_is_ready(batch, 110.0, True, 0))
        self.assertFalse(clip_batch_is_ready(batch, 110.0, False, 1))
        self.assertFalse(clip_batch_is_ready(batch, 109.9, False, 0))
        self.assertTrue(clip_batch_is_ready(batch, 110.0, False, 0))

    def test_distinct_ordinal_kill_notices_split_even_before_generic_quiet_gap(self):
        active = {
            "signals": ["ordinal_kill"],
            "individual_kill_signature": "ORDINAL:1STKILL",
        }
        self.assertTrue(
            should_split_active_kill_candidate(active, "2ND KILL", ["ordinal_kill"])
        )

    def test_ordinal_to_generic_elimination_text_does_not_split_same_kill_card(self):
        active = {
            "signals": ["ordinal_kill"],
            "individual_kill_signature": "ORDINAL:70THKILL",
        }
        self.assertFalse(
            should_split_active_kill_candidate(
                active, "100 ELIMINATION", ["elimination"]
            )
        )

    def test_different_ordinal_numbers_split_kill_candidates(self):
        active = {
            "signals": ["ordinal_kill"],
            "individual_kill_signature": "ORDINAL:1STKILL",
        }
        self.assertTrue(
            should_split_active_kill_candidate(active, "2ND KILL", ["ordinal_kill"])
        )

    def test_downed_candidate_timestamp_moves_to_first_confirmed_kill(self):
        candidate = {
            "individual_kill_signature": "",
            "first_seen_monotonic": 10.0,
            "last_seen_monotonic": 14.0,
            "elapsed_seconds": 5.0,
            "observed_at": "downed",
            "video_time_seconds": None,
            "timing_source": "observer_monotonic",
        }
        changed = set_candidate_kill_timestamp(
            candidate,
            "5TH KILL",
            ["ordinal_kill"],
            now=20.0,
            run_started=5.0,
            observed_at="confirmed-kill",
        )
        self.assertTrue(changed)
        self.assertEqual(candidate["first_seen_monotonic"], 20.0)
        self.assertEqual(candidate["last_seen_monotonic"], 20.0)
        self.assertEqual(candidate["elapsed_seconds"], 15.0)
        self.assertEqual(candidate["observed_at"], "confirmed-kill")
        self.assertEqual(candidate["individual_kill_signature"], "ORDINAL:5THKILL")

    def test_benchmark_kill_timestamp_uses_current_media_cursor(self):
        candidate = {"individual_kill_signature": ""}
        changed = set_candidate_kill_timestamp(
            candidate,
            "6TH KILL",
            ["ordinal_kill"],
            now=50.0,
            run_started=10.0,
            observed_at="media-kill",
            benchmark_mode=True,
            media_position_seconds=420.125,
        )
        self.assertTrue(changed)
        self.assertEqual(candidate["elapsed_seconds"], 420.125)
        self.assertEqual(candidate["video_time_seconds"], 420.125)
        self.assertEqual(candidate["timing_source"], "obs_media_cursor")

    def test_downed_only_or_already_timestamped_candidate_is_not_reanchored(self):
        candidate = {
            "individual_kill_signature": "ORDINAL:5THKILL",
            "first_seen_monotonic": 20.0,
            "elapsed_seconds": 15.0,
        }
        self.assertFalse(set_candidate_kill_timestamp(
            candidate, "ENEMY DOWNED", ["enemy_downed"], 30.0, 5.0, "later"
        ))
        self.assertFalse(set_candidate_kill_timestamp(
            candidate, "6TH KILL", ["ordinal_kill"], 30.0, 5.0, "later"
        ))
        self.assertEqual(candidate["first_seen_monotonic"], 20.0)
        self.assertEqual(candidate["elapsed_seconds"], 15.0)

    def test_same_ordinal_with_changing_xp_does_not_split(self):
        first = individual_kill_signature("4TH KILL +100 XP")
        repeated = individual_kill_signature("4TH KILL +150 XP")
        self.assertEqual(first, repeated)
        active = {
            "signals": ["ordinal_kill"],
            "individual_kill_signature": first,
        }
        self.assertFalse(
            should_split_active_kill_candidate(
                active, "4TH KILL +150 XP", ["ordinal_kill"]
            )
        )

    def test_banner_alone_does_not_split_or_create_an_individual_kill(self):
        active = {
            "signals": ["ordinal_kill"],
            "individual_kill_signature": "ORDINAL:1STKILL",
        }
        self.assertFalse(
            should_split_active_kill_candidate(active, "DOUBLE KILL", ["double_kill"])
        )
        self.assertFalse(should_collect_hud_candidate(["double_kill"], None))

    def test_auto_save_is_default_and_observe_only_is_explicit_opt_out(self):
        self.assertTrue(auto_save_enabled(observe_only=False))
        self.assertFalse(auto_save_enabled(observe_only=True))


    def test_truncated_qwen_response_is_retried_with_larger_output_budget(self):
        self.assertTrue(
            should_retry_with_more_output_tokens(
                {"done_reason": "length"}, 128, 256
            )
        )
        self.assertFalse(
            should_retry_with_more_output_tokens(
                {"done_reason": "stop"}, 128, 256
            )
        )
        self.assertFalse(
            should_retry_with_more_output_tokens(
                {"done_reason": "length"}, 256, 256
            )
        )


    def test_ollama_timeout_is_bounded_for_safe_shutdown(self):
        self.assertEqual(
            ollama_timeout_seconds({"ollama": {"timeout_seconds": 35}}),
            35.0,
        )
        self.assertEqual(
            ollama_timeout_seconds({"ollama": {"timeout_seconds": 900}}),
            120.0,
        )
        self.assertEqual(
            ollama_timeout_seconds({"ollama": {"timeout_seconds": 2}}),
            5.0,
        )
        self.assertEqual(ollama_timeout_seconds({}), 35.0)


    def test_media_input_position_converts_milliseconds_to_video_seconds(self):
        self.assertEqual(
            media_input_position_seconds({"mediaCursor": 12345}),
            12.345,
        )
        self.assertEqual(
            media_input_position_seconds({"mediaDuration": 900010}, "mediaDuration"),
            900.01,
        )

    def test_media_input_position_rejects_missing_invalid_or_nonfinite_values(self):
        self.assertIsNone(media_input_position_seconds(None))
        self.assertIsNone(media_input_position_seconds({}))
        self.assertIsNone(media_input_position_seconds({"mediaCursor": -1}))
        self.assertIsNone(media_input_position_seconds({"mediaCursor": "12000"}))
        self.assertIsNone(media_input_position_seconds({"mediaCursor": True}))
        self.assertIsNone(media_input_position_seconds({"mediaCursor": float("inf")}))

    def test_aitum_obs33_compatible_version_check(self):
        self.assertTrue(version_at_least("1.6.8", (1, 6, 7)))
        self.assertTrue(version_at_least("1.6.7", (1, 6, 7)))
        self.assertFalse(version_at_least("1.6.6", (1, 6, 7)))

    def test_aitum_clip_request_targets_canvas_and_logs_acknowledgement(self):
        import json
        import tempfile
        from pathlib import Path

        class FakeAitum:
            def __init__(self):
                self.status_dimensions = None
                self.save_dimensions = None

            def get_aitum_status(self, width, height):
                self.status_dimensions = (width, height)
                return {"success": True, "backtrack": True}

            def save_aitum_backtrack(self, width, height):
                self.save_dimensions = (width, height)
                return {"success": True}

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            candidate = {"event_id": "EVT-AITUM-01"}
            fake = FakeAitum()
            aitum_config = {"canvas_width": 1080, "canvas_height": 1920}
            request_aitum_clip(fake, candidate, root, aitum_config)
            record = json.loads((root / "events.jsonl").read_text(encoding="utf-8").strip())

        self.assertEqual(fake.status_dimensions, (1080, 1920))
        self.assertEqual(fake.save_dimensions, (1080, 1920))
        self.assertTrue(record["clip_save_requested"])
        self.assertIsNone(record["clip_saved"])
        self.assertEqual(record["clip_save_backend"], "aitum_vertical_backtrack")
        self.assertEqual(record["aitum_canvas_width"], 1080)
        self.assertEqual(record["aitum_canvas_height"], 1920)
        self.assertTrue(record["requested_at"])


    def test_benchmark_clip_request_never_contacts_aitum(self):
        import json
        import tempfile
        from pathlib import Path

        class ForbiddenAitum:
            def get_aitum_status(self, width, height):
                raise AssertionError("O benchmark não pode consultar nem alterar o Aitum.")

            def save_aitum_backtrack(self, width, height):
                raise AssertionError("O benchmark não pode pedir clips ao Aitum.")

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            requested = request_aitum_clip(
                ForbiddenAitum(),
                {
                    "event_id": "SEQ-TEST",
                    "sequence_id": "SEQ-TEST",
                    "clip_id": "CLIP-TEST",
                    "clip_category": "double_kill",
                    "event_ids": ["K1", "K2"],
                    "event_count": 2,
                },
                root,
                {"canvas_width": 1080, "canvas_height": 1920},
                benchmark_mode=True,
            )
            record = json.loads(
                (root / "events.jsonl").read_text(encoding="utf-8").strip()
            )

        self.assertFalse(requested)
        self.assertFalse(record["clip_save_requested"])
        self.assertTrue(record["clip_request_suppressed"])
        self.assertEqual(record["clip_save_backend"], "benchmark_dry_run")
        self.assertEqual(record["event_count"], 2)

    def test_save_kill_sequence_benchmark_persists_sequence_without_aitum(self):
        import json
        import tempfile
        from pathlib import Path

        class ForbiddenAitum:
            def get_aitum_status(self, width, height):
                raise AssertionError("Não devia contactar o Aitum no benchmark.")

            def save_aitum_backtrack(self, width, height):
                raise AssertionError("Não devia pedir um clip ao Aitum no benchmark.")

        sequence = {
            "record_type": "sequence",
            "sequence_id": "SEQ-BENCH-01",
            "event_id": "SEQ-BENCH-01",
            "category": "double_kill",
            "clip_category": "double_kill",
            "event_count": 2,
            "event_ids": ["K1", "K2"],
            "event_details": [],
            "modifiers": [],
            "start_observed_at": "2026-12-11T12:00:00+00:00",
            "end_observed_at": "2026-12-11T12:00:02+00:00",
            "start_seconds": 300,
            "end_seconds": 302,
            "gap_seconds": 5.0,
            "clip_id": "CLIP-BENCH-01",
        }

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            save_kill_sequence(
                ForbiddenAitum(),
                sequence,
                root,
                {"canvas_width": 1080, "canvas_height": 1920},
                benchmark_mode=True,
            )
            sequence_rows = [
                json.loads(line)
                for line in (root / "sequences.jsonl").read_text(encoding="utf-8").splitlines()
            ]
            clip_row = json.loads(
                (root / "events.jsonl").read_text(encoding="utf-8").strip()
            )

        self.assertEqual(sequence_rows[0]["category"], "double_kill")
        self.assertEqual(sequence_rows[0]["event_ids"], ["K1", "K2"])
        self.assertEqual(sequence_rows[1]["status"], "benchmark_request_suppressed")
        self.assertTrue(clip_row["clip_request_suppressed"])

    def test_aitum_clip_request_refuses_inactive_backtrack(self):
        import tempfile
        from pathlib import Path

        class FakeAitum:
            def get_aitum_status(self, width, height):
                self.dimensions = (width, height)
                return {"success": True, "backtrack": False}

            def save_aitum_backtrack(self, width, height):
                raise AssertionError("Não devia pedir para guardar com o buffer inativo.")

        with tempfile.TemporaryDirectory() as folder:
            fake = FakeAitum()
            with self.assertRaisesRegex(RuntimeError, "Backtrack.*não está ativo"):
                request_aitum_clip(
                    fake,
                    {"event_id": "EVT-AITUM-02"},
                    Path(folder),
                    {"canvas_width": 1080, "canvas_height": 1920},
                )
            self.assertEqual(fake.dimensions, (1080, 1920))

    def test_enemy_downed_hud_signal_does_not_directly_recommend_clip(self):
        result = hud_trigger_result({
            "signals": ["enemy_downed"],
            "ocr_text": "50 XP\\nENEMY DOWNED",
        })
        self.assertIsNone(result)

    def test_scoreboard_map_ocr_suppresses_false_elimination_signal(self):
        text = (
            "MATCH STATUS SCOREBOARD GULAG TIMER CIRCLE TIMER "
            "LEGEND Squad Squad Ping Eliminated"
        )
        self.assertTrue(is_menu_or_map_screen(text))
        self.assertEqual(detect_hud_signals(text), [])
        self.assertIsNone(hud_trigger_result({
            "signals": ["elimination"], "ocr_text": text,
        }))

    def test_generic_elimination_text_is_not_a_kill_candidate(self):
        self.assertNotIn("elimination", detect_hud_signals("SQUAD Eliminated"))
        signals = detect_hud_signals("ELIMINATION")
        self.assertIn("elimination", signals)
        self.assertFalse(should_collect_hud_candidate(signals, None))
        self.assertIsNone(hud_trigger_result({"signals": signals, "ocr_text": "ELIMINATION"}))

    def test_multikill_banner_alone_never_confirms_or_starts_a_kill(self):
        result = hud_trigger_result({
            "signals": ["double_kill"],
            "ocr_text": "DOUBLE KILL",
        })
        self.assertIsNone(result)
        self.assertFalse(should_collect_hud_candidate(["double_kill"], None))
        self.assertFalse(should_collect_hud_candidate(["triple_kill"], None))
        self.assertFalse(should_collect_hud_candidate(["fury_kill"], None))

    def test_ordinal_kill_counter_is_the_only_individual_kill_confirmation(self):
        signals = detect_hud_signals("470 XP ENEMY DOWNED 4TH KILL")
        self.assertIn("ordinal_kill", signals)
        self.assertIn("enemy_downed", signals)
        result = hud_trigger_result({
            "signals": signals,
            "ocr_text": "470 XP ENEMY DOWNED 4TH KILL",
        })
        self.assertIsNotNone(result)
        self.assertEqual(result["decision"], "save_clip")
        self.assertEqual(result["category"], "elimination")
        self.assertEqual(ordinal_kill_number("470 XP ENEMY DOWNED 4TH KILL"), 4)
        self.assertTrue(should_collect_hud_candidate(signals, None))

    def test_tenth_and_spaced_ordinal_kill_are_detected(self):
        for text in ("10TH KILL", "10 TH KILL", "1ST: KILL"):
            with self.subTest(text=text):
                signals = detect_hud_signals(text)
                self.assertIn("ordinal_kill", signals)
                result = hud_trigger_result({"signals": signals, "ocr_text": text})
                self.assertIsNotNone(result)
                self.assertEqual(result["category"], "elimination")

    def test_one_shot_one_kill_is_not_a_kill_without_an_ordinal_counter(self):
        signals = detect_hud_signals("ONE SHOT, ONE KILL")
        self.assertIn("one_shot_one_kill", signals)
        self.assertIsNone(hud_trigger_result({
            "signals": signals,
            "ocr_text": "ONE SHOT, ONE KILL",
        }))
        self.assertFalse(should_collect_hud_candidate(signals, None))

    def test_headshot_without_ordinal_does_not_start_candidate_or_use_qwen(self):
        self.assertIsNone(hud_trigger_result({
            "signals": ["headshot"],
            "ocr_text": "HEADSHOT",
        }))
        self.assertFalse(should_collect_hud_candidate(["headshot"], None))

    def test_lower_centre_eliminated_box_is_metadata_not_kill_confirmation(self):
        text = "ELIMINATED"
        boxes = [{
            "text": "ELIMINATED",
            "x_norm": 0.4188,
            "y_norm": 0.7911,
        }]
        signals = detect_hud_signals(text, boxes)
        self.assertIn("elimination_card", signals)
        self.assertFalse(has_confirmed_elimination_card({
            "signals": signals, "ocr_text": text, "ocr_word_boxes": boxes,
        }))
        self.assertIsNone(hud_trigger_result({
            "signals": signals, "ocr_text": text, "ocr_word_boxes": boxes,
        }))
        self.assertFalse(should_collect_hud_candidate(signals, None))

    def test_lower_centre_eliminated_box_is_suppressed_on_scoreboard(self):
        text = "MATCH STATUS SCOREBOARD GULAG TIMER CIRCLE TIMER ELIMINATED"
        boxes = [{
            "text": "ELIMINATED",
            "x_norm": 0.4188,
            "y_norm": 0.7911,
        }]
        self.assertEqual(detect_hud_signals(text, boxes), [])
        self.assertIsNone(hud_trigger_result({
            "signals": [],
            "ocr_text": text,
            "ocr_word_boxes": boxes,
        }))

    def test_lower_centre_eliminated_card_does_not_reanchor_a_candidate(self):
        candidate = {
            "individual_kill_signature": "",
            "first_seen_monotonic": 10.0,
            "last_seen_monotonic": 14.0,
            "elapsed_seconds": 5.0,
            "observed_at": "downed",
            "video_time_seconds": None,
            "timing_source": "observer_monotonic",
        }
        changed = set_candidate_kill_timestamp(
            candidate,
            "ELIMINATED",
            ["elimination_card"],
            now=20.0,
            run_started=5.0,
            observed_at="elimination-card",
            benchmark_mode=True,
            media_position_seconds=420.569,
        )
        self.assertFalse(changed)
        self.assertEqual(candidate["first_seen_monotonic"], 10.0)
        self.assertEqual(candidate["elapsed_seconds"], 5.0)
        self.assertIsNone(candidate["video_time_seconds"])
        self.assertEqual(candidate["individual_kill_signature"], "")

    def test_finalization_rejects_lower_centre_eliminated_card_without_ordinal(self):
        import tempfile
        from concurrent.futures import ThreadPoolExecutor
        from pathlib import Path

        candidate = {
            "event_id": "EVT-ELIMINATED-CARD",
            "observed_at": "2026-12-11T22:36:20+00:00",
            "elapsed_seconds": 420.569,
            "ocr_text": "ELIMINATED",
            "signals": ["elimination_card"],
            "ocr_word_boxes": [{
                "text": "ELIMINATED",
                "x_norm": 0.4188,
                "y_norm": 0.7911,
            }],
        }
        pending = []
        with tempfile.TemporaryDirectory() as folder, ThreadPoolExecutor(max_workers=1) as executor:
            finalize_candidate(
                candidate, executor, default_config(), pending, 1, Path(folder), False
            )
        self.assertEqual(candidate["decision_source"], "rule_unconfirmed")
        self.assertEqual(pending, [])

    def test_lower_centre_eliminated_kill_card_is_not_kill_confirmation(self):
        candidate = {
            "signals": ["enemy_downed", "headshot"],
            "ocr_text": "ENEMY DOWNED PlayerA\nHEADSHOT\nELIMINATED: PlayerA",
            "ocr_word_boxes": [{
                "text": "ELIMINATED",
                "x_norm": 0.4188,
                "y_norm": 0.7911,
            }],
        }
        self.assertFalse(has_confirmed_elimination_card(candidate))
        self.assertIsNone(hud_trigger_result(candidate))

    def test_eliminated_word_outside_lower_centre_does_not_confirm(self):
        candidate = {
            "signals": ["headshot"],
            "ocr_text": "HEADSHOT\nELIMINATED",
            "ocr_word_boxes": [{
                "text": "ELIMINATED",
                "x_norm": 0.4188,
                "y_norm": 0.40,
            }],
        }
        self.assertFalse(has_confirmed_elimination_card(candidate))
        self.assertIsNone(hud_trigger_result(candidate))

    def test_scoreboard_suppresses_lower_centre_eliminated_kill_card(self):
        candidate = {
            "signals": ["headshot"],
            "ocr_text": "MATCH STATUS SCOREBOARD GULAG TIMER CIRCLE TIMER HEADSHOT ELIMINATED",
            "ocr_word_boxes": [{
                "text": "ELIMINATED",
                "x_norm": 0.4188,
                "y_norm": 0.7911,
            }],
        }
        self.assertFalse(has_confirmed_elimination_card(candidate))
        self.assertIsNone(hud_trigger_result(candidate))

    def test_finalization_requires_ordinal_even_when_headshot_and_eliminated_are_present(self):
        import tempfile
        from concurrent.futures import ThreadPoolExecutor
        from pathlib import Path

        candidate = {
            "event_id": "EVT-KILL-CARD",
            "observed_at": "2026-12-11T20:01:00+00:00",
            "elapsed_seconds": 398.297,
            "ocr_text": "ENEMY DOWNED PlayerA\nHEADSHOT\nELIMINATED: PlayerA",
            "signals": ["enemy_downed", "headshot"],
            "ocr_word_boxes": [{
                "text": "ELIMINATED",
                "x_norm": 0.4188,
                "y_norm": 0.7911,
            }],
        }
        pending = []
        with tempfile.TemporaryDirectory() as folder, ThreadPoolExecutor(max_workers=1) as executor:
            finalize_candidate(
                candidate, executor, default_config(), pending, 1, Path(folder), False
            )
        self.assertEqual(candidate["decision_source"], "rule_unconfirmed")
        self.assertEqual(pending, [])

    def test_qwen_image_preparation_sends_one_resized_frame(self):
        import base64
        from io import BytesIO
        from PIL import Image

        frames = []
        for color in ("red", "blue", "green"):
            buffer = BytesIO()
            Image.new("RGB", (1600, 900), color=color).save(buffer, format="JPEG")
            frames.append(buffer.getvalue())

        originals = list(frames)
        prepared, encoded = prepare_qwen_images(
            frames, max_images=1, max_width=1280, max_height=720, quality=78
        )

        self.assertEqual(len(prepared), 1)
        self.assertEqual(len(encoded), 1)
        with Image.open(BytesIO(base64.b64decode(encoded[0]))) as result:
            self.assertEqual(result.size, (1280, 720))
        self.assertEqual(frames, originals)

    def test_qwen_image_preparation_rejects_invalid_limits(self):
        with self.assertRaises(ValueError):
            prepare_qwen_images([b"image"], max_images=0)

    def test_default_profile_is_low_impact(self):
        config = default_config()
        self.assertEqual(config["analysis"]["num_ctx"], 4096)
        self.assertEqual(config["analysis"]["clip_quiet_seconds"], 10.0)
        self.assertEqual(config["analysis"]["num_predict"], 128)
        self.assertEqual(config["analysis"]["qwen_max_images"], 1)
        self.assertEqual(config["analysis"]["max_pending_qwen"], 1)
        self.assertEqual(config["capture"]["interval_seconds"], 0.5)
        self.assertEqual(config["capture"]["image_width"], 1600)
        self.assertEqual(config["capture"]["image_height"], 900)
        self.assertEqual(config["capture"]["image_quality"], 90)
        self.assertEqual(config["aitum"]["canvas_width"], 1080)
        self.assertEqual(config["aitum"]["canvas_height"], 1920)

    def test_context_limit_error_triggers_single_larger_context_retry(self):
        detail = "request (5798 tokens) exceeds the available context size (4096 tokens)"
        self.assertTrue(should_retry_with_larger_context(400, detail, 4096, 8192))

    def test_unrelated_ollama_error_does_not_trigger_context_retry(self):
        self.assertFalse(should_retry_with_larger_context(400, "invalid format", 4096, 8192))

    def test_context_error_does_not_retry_when_already_at_8192(self):
        detail = "request (9000 tokens) exceeds the available context size (8192 tokens)"
        self.assertFalse(should_retry_with_larger_context(400, detail, 8192, 8192))

    def test_ocr_request_embeds_image_bytes_without_file_path(self):
        import base64

        image = b"fake-jpeg-bytes"
        request = build_ocr_request(image)
        self.assertEqual(base64.b64decode(request["image_base64"]), image)
        self.assertNotIn("path", request)
        self.assertEqual(request["regions"][0]["name"], "full_frame")
        self.assertTrue(request["details"])

    def test_capture_ocr_uses_configured_resolution_and_jpeg_quality(self):
        from io import BytesIO
        from PIL import Image

        buffer = BytesIO()
        Image.new("RGB", (1600, 900), "black").save(buffer, format="JPEG")
        jpeg = buffer.getvalue()

        class FakeObs:
            def get_source_screenshot(self, source_name, width, height, quality):
                self.args = (source_name, width, height, quality)
                return jpeg

        class FakeWorker:
            def request(self, payload):
                self.payload = payload
                return {
                    "width": 1600,
                    "height": 900,
                    "regions": [{"name": "full_frame", "text": "4TH KILL", "words": []}],
                }

        obs = FakeObs()
        worker = FakeWorker()
        image_data, text, dimensions, result = capture_ocr(
            obs,
            worker,
            "MIRABOX",
            {
                "image_width": 1600,
                "image_height": 900,
                "image_quality": 90,
            },
        )

        self.assertEqual(obs.args, ("MIRABOX", 1600, 900, 90))
        self.assertEqual(text, "4TH KILL")
        self.assertEqual(dimensions, (1600, 900))
        self.assertTrue(worker.payload["details"])
        self.assertEqual(image_data, jpeg)

    def test_read_recording_control_preserves_off_mode_and_source_name(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as folder:
            control_path = Path(folder) / ".recording-mode.json"
            control_path.write_text(
                json.dumps({
                    "mode": "off",
                    "source_name": "PS5 Capture",
                    "command_id": "source-switch",
                }),
                encoding="utf-8",
            )
            control = read_recording_control(control_path)

        self.assertEqual(control["mode"], "off")
        self.assertEqual(control["source_name"], "PS5 Capture")
        self.assertEqual(control["command_id"], "source-switch")

    def test_validate_obs_source_checks_available_input_and_image(self):
        from io import BytesIO
        from PIL import Image

        buffer = BytesIO()
        Image.new("RGB", (1920, 1080), "black").save(buffer, format="JPEG")
        jpeg = buffer.getvalue()

        class FakeObs:
            def get_inputs(self):
                return [
                    {"inputName": "Warzone", "inputKind": "game_capture"},
                    {"inputName": "PS5 Capture", "inputKind": "dshow_input"},
                ]

            def get_source_screenshot(self, source_name, width, height, quality):
                self.selected = (source_name, width, height, quality)
                return jpeg

        obs = FakeObs()
        dimensions = validate_obs_source(
            obs,
            "PS5 Capture",
            {"image_width": 1600, "image_height": 900, "image_quality": 90},
        )
        self.assertEqual(dimensions, (1920, 1080))
        self.assertEqual(obs.selected, ("PS5 Capture", 1600, 900, 90))
        with self.assertRaisesRegex(RuntimeError, "já não existe"):
            validate_obs_source(obs, "Missing", {"image_width": 1600})

    def test_ocr_debug_logs_only_changed_nonempty_text(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            previous = log_ocr_debug_sample(
                root, "", "2026-12-09T12:00:00+00:00", "4TH KILL",
                ["ordinal_kill"], (1600, 900), [],
            )
            previous = log_ocr_debug_sample(
                root, previous, "2026-12-09T12:00:00.5+00:00", "4TH KILL",
                ["ordinal_kill"], (1600, 900), [],
            )
            log_ocr_debug_sample(
                root, previous, "2026-12-09T12:00:01+00:00", "",
                [], (1600, 900), [],
            )
            log_ocr_debug_sample(
                root, "", "2026-12-09T12:00:02+00:00", "4TH KILL",
                ["ordinal_kill"], (1600, 900), [],
            )

            records = [
                json.loads(line)
                for line in (root / "ocr-debug.jsonl").read_text(encoding="utf-8").splitlines()
            ]

        self.assertEqual(len(records), 2)
        self.assertEqual(records[0]["ocr_text"], "4TH KILL")
        self.assertEqual(records[0]["image_width"], 1600)
        self.assertEqual(records[0]["image_height"], 900)

    def test_ocr_request_rejects_empty_image(self):
        with self.assertRaises(ValueError):
            build_ocr_request(b"")

    def test_ocr_word_boxes_keep_pixel_and_normalized_coordinates(self):
        result = extract_ocr_words({
            "width": 1280, "height": 720,
            "regions": [{"name": "full_frame", "words": [
                {"text": "ELIMINATION", "x": 640, "y": 180, "w": 120, "h": 24}
            ]}],
        })
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["text"], "ELIMINATION")
        self.assertEqual(result[0]["x_norm"], 0.5)
        self.assertEqual(result[0]["y_norm"], 0.25)

    def test_enemy_killed_text_is_metadata_not_kill_confirmation(self):
        signals = detect_hud_signals("50 XP | ENEMY KILLED")
        self.assertIn("enemy_killed", signals)
        self.assertFalse(should_collect_hud_candidate(signals, None))
        self.assertIsNone(hud_trigger_result({
            "signals": signals, "ocr_text": "50 XP | ENEMY KILLED",
        }))

    def test_short_enemy_down_is_downed_not_killed(self):
        signals = detect_hud_signals("50 XP | ENEMY DOWN")
        self.assertIn("enemy_downed", signals)
        self.assertNotIn("enemy_killed", signals)
        self.assertNotIn("elimination", signals)

    def test_armor_break_and_xp_are_not_candidate_events(self):
        self.assertEqual(detect_hud_signals("252 XP | ARMOR BREAK"), [])

    def test_double_triple_and_wipe_are_distinct(self):
        self.assertIn("double_kill", detect_hud_signals("DOUBLE KILL"))
        self.assertIn("triple_kill", detect_hud_signals("TRIPLE KILL"))
        self.assertIn("squad_wipe", detect_hud_signals("SQUAD WIPED"))

    def test_standalone_killed_is_not_promoted_to_enemy_killed(self):
        self.assertNotIn("enemy_killed", detect_hud_signals("150 XP | KILLED"))

    def test_normalization_is_stable(self):
        self.assertEqual(normalize_hud_text("  enemy   killed\n50 XP "), "ENEMY KILLED 50 XP")

    def test_qwen_down_is_not_renamed_as_kill(self):
        payload = {
            "decision": "save_clip",
            "category": "enemy_downed",
            "event_summary": "Um inimigo foi derrubado.",
            "visible_evidence": ["ENEMY DOWNED"],
            "uncertainty": "Não há eliminação visível.",
        }
        result = parse_qwen_response(raw_response(payload))
        self.assertTrue(result["event_summary"].startswith("Derrube observado"))
        self.assertEqual(result["category"], "enemy_downed")

    def test_qwen_rejects_truncated_output(self):
        payload = {
            "decision": "ignore", "category": "unknown", "event_summary": "",
            "visible_evidence": [], "uncertainty": "",
        }
        with self.assertRaises(ValueError):
            parse_qwen_response(raw_response(payload, done_reason="length"))

    def test_qwen_rejects_invalid_schema(self):
        with self.assertRaises(ValueError):
            parse_qwen_response(raw_response({"decision": "save_clip"}))

    def test_candidate_persists_all_three_qwen_evidence_images(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "candidate-frames").mkdir()
            candidate = {
                "event_id": "EVT-TEST",
                "images": [b"frame-one", b"frame-two", b"frame-three", b"frame-four"],
            }
            persist_candidate_images(candidate, root)
            self.assertEqual(len(candidate["image_paths"]), 3)
            self.assertEqual(
                [Path(path).read_bytes() for path in candidate["image_paths"]],
                [b"frame-two", b"frame-three", b"frame-four"],
            )
            self.assertEqual(candidate["image_path"], candidate["image_paths"][-1])

    def test_default_config_has_safe_full_match_recording_defaults(self):
        config = default_config()
        self.assertEqual(config["recording"]["directory"], "")
        self.assertEqual(config["recording"]["analysis_interval_seconds"], 1.0)
        self.assertEqual(config["recording"]["qwen_interval_seconds"], 30.0)
        self.assertEqual(config["recording"]["maximum_highlights"], 30)

    def test_default_config_is_local_only(self):
        config = default_config()
        self.assertEqual(config["ollama"]["url"], "http://127.0.0.1:11434")
        self.assertEqual(config["obs"]["url"], "ws://127.0.0.1:4455")

    def test_legacy_config_gets_default_aitum_canvas(self):
        import tempfile
        from pathlib import Path

        config = default_config()
        config["obs"]["source_name"] = "Captura de monitor"
        del config["analysis"]["clip_quiet_seconds"]
        del config["aitum"]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "config.json"
            path.write_text(json.dumps(config), encoding="utf-8")
            loaded = load_config(path)
        self.assertEqual(loaded["aitum"]["canvas_width"], 1080)
        self.assertEqual(loaded["aitum"]["canvas_height"], 1920)
        self.assertEqual(loaded["analysis"]["clip_quiet_seconds"], 10.0)

    def test_load_config_rejects_remote_ollama(self):
        config = default_config()
        config["obs"]["source_name"] = "Game Capture"
        config["ollama"]["url"] = "https://example.com"
        # Test validation by creating only a temporary config file.
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "config.json"
            path.write_text(json.dumps(config), encoding="utf-8")
            with self.assertRaises(ValueError):
                load_config(path)


if __name__ == "__main__":
    unittest.main()
