import unittest

from match_lifecycle import MatchLifecycleDetector, match_signal


IDLE_MENU = """
WARZONE
CAMOS
MAR-9
SIGNAL 50
REZL 12
FIND A MATCH
BATTLE ROYALE QUADS
SQUAD FILL
OPEN WAR SUMMARY
PLAYER LIST
PARTY
ONLINE
VIEW ALL FRIENDS
"""

MATCHMAKING = """
WARZONE
DAILY CHALLENGES
ALL CHALLENGES
LOBBY
SEARCHING FOR PLAYERS
SEARCHING FOR A MATCH
RESURGENCE QUADS REBIRTH ISLAND
CANCEL
"""

SELECT_CLASS = """
PING: 13 MS PACKET LOSS: 0 % 11:19PM
SELECT CLASS
CASUAL RESURGENCE
REBIRTH ISLAND
CUSTOM CLASS
"""

HELICOPTER_DEPLOYMENT = """
PING: 13 MS PACKET LOSS: 0 % 11:20PM
STRONGHOLD
PRISON
FACTORY
CHEMICAL ENGINEERING
"""

RESULT_3RD_PLACE = """
3RD PLACE
15 KILLS
2.67 E/D RATIO
6189 DAMAGE
1 CONTRACTS
6 WINSTREAKS
"""

MATCH_SUMMARY = """
CASUAL RESURGENCE
MATCH SUMMARY
SCOREBOARD
3RD PLACE
15 KILLS
6 DEATHS
1 CONTRACTS
1 ASSISTS
6189 TOTAL DAMAGE
"""


class MatchLifecycleTests(unittest.TestCase):
    def test_warmup_is_a_match_start_signal(self):
        self.assertEqual(match_signal("WARMING UP"), ("start", "WARMING UP"))

    def test_active_hud_can_recover_start_after_warmup_was_missed(self):
        detector = MatchLifecycleDetector()
        self.assertIsNone(detector.observe("GULAG TIMER 00:30"))
        self.assertIsNone(detector.observe("BUY STATION"))
        event = detector.observe("GULAG")
        self.assertEqual(event.event, "started")
        self.assertTrue(detector.in_match)

    def test_start_requires_multiple_samples(self):
        detector = MatchLifecycleDetector()
        self.assertIsNone(detector.observe("WARMING UP"))
        self.assertIsNone(detector.observe("WARMING UP"))
        self.assertEqual(detector.observe("WARMING UP").event, "started")

    def test_idle_warzone_menu_matches_supplied_first_screenshot(self):
        self.assertEqual(match_signal(IDLE_MENU), ("end", "WARZONE MAIN MENU"))

    def test_idle_menu_can_be_recognized_when_ocr_misses_find_a_match(self):
        partial = IDLE_MENU.replace("FIND A MATCH", "")
        self.assertEqual(match_signal(partial), ("end", "WARZONE MAIN MENU"))

    def test_idle_menu_ends_recording_on_first_sample(self):
        detector = MatchLifecycleDetector()
        detector.force_start()
        event = detector.observe(IDLE_MENU)
        self.assertEqual(event.event, "ended")
        self.assertEqual(event.signal, "WARZONE MAIN MENU")
        self.assertEqual(event.confirmations, 1)
        self.assertFalse(detector.in_match)

    def test_matchmaking_screen_is_not_the_idle_home_menu(self):
        self.assertEqual(match_signal(MATCHMAKING), (None, None))
        detector = MatchLifecycleDetector()
        detector.force_start()
        self.assertIsNone(detector.observe(MATCHMAKING))
        self.assertTrue(detector.in_match)

    def test_select_class_pre_lobby_does_not_start_even_with_network_hud(self):
        self.assertEqual(match_signal(SELECT_CLASS), (None, None))
        detector = MatchLifecycleDetector()
        for _ in range(5):
            self.assertIsNone(detector.observe(SELECT_CLASS))
        self.assertFalse(detector.in_match)

    def test_helicopter_deployment_hud_starts_match(self):
        self.assertEqual(
            match_signal(HELICOPTER_DEPLOYMENT),
            ("active", "WARZONE DEPLOYMENT HUD"),
        )
        detector = MatchLifecycleDetector()
        self.assertIsNone(detector.observe(HELICOPTER_DEPLOYMENT))
        self.assertIsNone(detector.observe(HELICOPTER_DEPLOYMENT))
        event = detector.observe(HELICOPTER_DEPLOYMENT)
        self.assertEqual(event.event, "started")
        self.assertTrue(detector.in_match)

    def test_3rd_place_screen_does_not_stop_recording_before_return_to_menu(self):
        self.assertEqual(match_signal(RESULT_3RD_PLACE), (None, None))
        detector = MatchLifecycleDetector()
        detector.force_start()
        for _ in range(5):
            self.assertIsNone(detector.observe(RESULT_3RD_PLACE))
        self.assertTrue(detector.in_match)

    def test_match_summary_scoreboard_does_not_stop_recording(self):
        self.assertEqual(match_signal(MATCH_SUMMARY), (None, None))
        detector = MatchLifecycleDetector()
        detector.force_start()
        for _ in range(5):
            self.assertIsNone(detector.observe(MATCH_SUMMARY))
        self.assertTrue(detector.in_match)

    def test_victory_text_alone_does_not_stop_recording(self):
        detector = MatchLifecycleDetector()
        detector.force_start()
        for _ in range(5):
            self.assertIsNone(detector.observe("WARZONE VICTORY"))
        self.assertTrue(detector.in_match)

    def test_enemy_squad_eliminated_is_not_a_match_end(self):
        self.assertEqual(match_signal("SQUAD ELIMINATED"), (None, None))
        detector = MatchLifecycleDetector()
        detector.force_start()
        for _ in range(5):
            self.assertIsNone(detector.observe("SQUAD ELIMINATED"))
        self.assertTrue(detector.in_match)

    def test_own_squad_eliminated_is_not_end_until_home_menu(self):
        detector = MatchLifecycleDetector()
        detector.force_start()
        for _ in range(5):
            self.assertIsNone(detector.observe("YOUR SQUAD WAS ELIMINATED"))
        self.assertTrue(detector.in_match)

    def test_scoreboard_map_gulag_timer_does_not_start_a_match(self):
        text = "MATCH STATUS SCOREBOARD GULAG TIMER CIRCLE TIMER LEGEND"
        self.assertEqual(match_signal(text), (None, None))
        detector = MatchLifecycleDetector()
        for _ in range(5):
            self.assertIsNone(detector.observe(text))
        self.assertFalse(detector.in_match)

    def test_return_to_lobby_button_alone_does_not_end_a_match(self):
        self.assertEqual(match_signal("RETURN TO LOBBY"), (None, None))
        detector = MatchLifecycleDetector()
        detector.force_start()
        for _ in range(5):
            self.assertIsNone(detector.observe("RETURN TO LOBBY"))
        self.assertTrue(detector.in_match)

    def test_partial_challenge_menu_without_find_match_is_not_match_end(self):
        text = "WARZONE DAILY CHALLENGES ALL CHALLENGES PARTY ONLINE"
        self.assertEqual(match_signal(text), (None, None))

    def test_waiting_party_in_game_is_not_the_warzone_home_menu(self):
        text = "WAITING PARTY IN-GAME FOR 4:16 CONNECTING"
        self.assertEqual(match_signal(text), (None, None))
        detector = MatchLifecycleDetector()
        detector.force_start()
        for _ in range(5):
            self.assertIsNone(detector.observe(text))
        self.assertTrue(detector.in_match)

    def test_manual_overrides_reset_confirmation_windows(self):
        detector = MatchLifecycleDetector()
        detector.observe("WARMING UP")
        started = detector.force_start("BOTÃO")
        self.assertEqual(started.signal, "BOTÃO")
        ended = detector.force_end("BOTÃO")
        self.assertEqual(ended.event, "ended")
        self.assertFalse(detector.in_match)


if __name__ == "__main__":
    unittest.main()
