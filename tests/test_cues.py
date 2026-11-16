import unittest

from mvcfc_access.cues import BattleView, CueState, beep_interval, beacon_pcm


class CueTests(unittest.TestCase):
    def battle(self, **changes):
        values = dict(key=(4, 1), x=(80.0, 230.0), health=(100, 100),
                      meter=(0, 0), meter_label="super", label=("Player 1", "Player 2"))
        values.update(changes)
        return BattleView(**values)

    def test_loss_of_battle_context_clears_distance_and_old_health(self):
        state = CueState()
        state.update(self.battle(health=(60, 70)), 0.0)
        self.assertTrue(state.beep_due(0.0))
        state.update(None, 0.1)
        self.assertFalse(state.beep_due(2.0))
        self.assertEqual(state.status(), "Combat information unavailable.")
        messages = state.update(self.battle(health=(100, 100)), 2.1)
        self.assertEqual(messages, ())

    def test_health_reports_threshold_and_honors_player_identity(self):
        state = CueState()
        state.update(self.battle(), 0.0)
        self.assertEqual(state.update(self.battle(health=(96, 100)), 0.2), ())
        self.assertEqual(state.update(self.battle(health=(87, 100)), 0.8), ("Player 1 health 87 percent.",))

    def test_track_player_and_crossup_use_current_positions(self):
        state = CueState()
        state.update(self.battle(), 0.0)
        self.assertIn("left", state.status())
        state.player = 1
        self.assertIn("right", state.status())
        new = self.battle(x=(260.0, 120.0))
        self.assertEqual(state.update(new, 0.3), ())
        self.assertEqual(state.update(new, 0.4), ("You are on the left.",))

    def test_meter_alerts_only_when_whole_stock_changes(self):
        state = CueState()
        state.update(self.battle(), 0.0)
        self.assertEqual(state.update(self.battle(meter=(0.9, 0)), 0.5), ())
        self.assertEqual(state.update(self.battle(meter=(1.0, 0)), 1.0), ("Super level 1.",))

    def test_delayed_health_announcement_reads_the_current_value(self):
        state = CueState()
        state.update(self.battle(), 0.0)
        self.assertEqual(state.update(self.battle(health=(80, 100)), 0.1, allow_speech=False), ())
        self.assertEqual(state.update(self.battle(health=(76, 100)), 0.8), ("Player 1 health 76 percent.",))
        state.update(self.battle(), 1.2)
        self.assertEqual(state.update(self.battle(health=(76, 100)), 2.0), ("Player 1 health 76 percent.",))

    def test_tag_change_never_compares_two_different_fighters(self):
        state = CueState()
        state.update(self.battle(label=("Wolverine", "Ryu")), 0.0)
        messages = state.update(self.battle(label=("Jin", "Ryu"), health=(25, 100)), 0.6)
        self.assertEqual(messages, ("Player 1. Jin. Health 25 percent.",))

    def test_beep_uses_current_spacing_before_previous_interval_elapsed(self):
        state = CueState()
        state.update(self.battle(), 0.0)
        self.assertTrue(state.beep_due(0.0))
        state.update(self.battle(x=(80.0, 85.0)), 0.21)
        self.assertTrue(state.beep_due(0.21))

    def test_beacon_keeps_reference_cadence_and_pcm(self):
        self.assertAlmostEqual(beep_interval(0, 100), 0.150)
        self.assertAlmostEqual(beep_interval(100, 100), 0.825)
        self.assertAlmostEqual(beep_interval(200, 100), 1.500)
        pcm = beacon_pcm()
        self.assertEqual(len(pcm), 44100 * 80 // 1000 * 4)
        self.assertEqual(pcm[:4], bytes(4))
        self.assertEqual(pcm[1120:1124], pcm[1122:1124] * 2)


if __name__ == "__main__":
    unittest.main()
