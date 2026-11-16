import ctypes
import os
from pathlib import Path
import subprocess
import sys
import unittest

from mvcfc_access.arcade import ArcadeFrame
from mvcfc_access.mvc2 import Mvc2Frame
from mvcfc_access.native_state import NativeMenu as Menu


class SpeechLog:
    def __init__(self):
        self.messages = []
        self.stopped = False

    def say(self, message):
        self.messages.append(message)
        return True

    def stop(self):
        self.stopped = True


class Beacon:
    def stop(self):
        pass


class NativeHostTests(unittest.TestCase):
    def test_package_import_does_not_require_image_or_ocr_modules(self):
        result = subprocess.run(
            [sys.executable, "-S", "-c", """
import sys

class RejectImageModules:
    def find_spec(self, fullname, path=None, target=None):
        if fullname.partition('.')[0] in {'PIL', 'numpy', 'winrt'} or fullname in {
            'mvcfc_access.app', 'mvcfc_access.capture', 'mvcfc_access.menus',
            'mvcfc_access.mvc2_hud', 'mvcfc_access.mvc2_selection', 'mvcfc_access.visible_text',
        }:
            raise AssertionError('Native host imported ' + fullname)

sys.meta_path.insert(0, RejectImageModules())
from mvcfc_access.native_host import run
"""],
            cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_current_process_reads_the_loaded_executable_and_live_memory(self):
        from mvcfc_access.win32 import ReadOnlyProcess, current_executable

        payload = ctypes.create_string_buffer(b"native reader verification")
        process = ReadOnlyProcess.current()
        try:
            self.assertEqual(process.pid, os.getpid())
            self.assertEqual(process.read(process.module_base, 2), b"MZ")
            self.assertEqual(process.read(ctypes.addressof(payload), ctypes.sizeof(payload)), payload.raw)
            self.assertEqual(current_executable().suffix, ".exe")
        finally:
            process.close()


class NativeControlsTests(unittest.TestCase):
    def setUp(self):
        from mvcfc_access.native_host import NativeControls

        self.speech = SpeechLog()
        self.controls = NativeControls(self.speech, Beacon())

    def test_focus_changes_speak_once_and_overview_deduplicates(self):
        from mvcfc_access.native_host import F8

        self.controls.observe(Menu("Main Menu", "Offline Play"), 1.0)
        focused = Menu("Main Menu", "Gallery", ("Offline Play", "Gallery", "Gallery"))
        self.controls.observe(focused, 1.1)
        self.controls.observe(focused, 1.2)
        self.controls.hotkeys(1.3, {F8}, shift=True)
        self.controls.hotkeys(1.4, {F8}, shift=True)
        self.assertEqual(self.speech.messages, [
            "Main Menu. Offline Play.", "Gallery.", "Main Menu. Gallery. Offline Play.",
        ])

    def test_unsupported_screen_and_reacquired_held_key(self):
        from mvcfc_access.native_host import F8

        self.controls.observe(Menu("Main Menu", "Offline Play"), 1.0)
        self.controls.lose_focus(1.1)
        self.controls.sync_keys({F8})
        self.controls.hotkeys(1.2, {F8})
        self.assertTrue(self.speech.stopped)
        self.assertEqual(self.speech.messages, ["Main Menu. Offline Play."])
        self.controls.hotkeys(1.3, set())
        self.controls.hotkeys(1.4, {F8})
        self.assertEqual(self.speech.messages[-1], "Screen information unavailable.")

    def test_personal_prompt_is_spoken_without_logging_values(self):
        from mvcfc_access.native_host import F8

        with self.assertLogs("mvcfc", level="INFO") as log:
            self.controls.observe(Menu("Enter your age", "37"), 1.0)
            self.controls.hotkeys(1.1, {F8})
        self.assertEqual(self.speech.messages, ["Enter your age. 37."] * 2)
        self.assertEqual(log.output, ["INFO:mvcfc:First native menu announcement accepted by Prism."])

    def test_only_current_local_game_has_combat_cues(self):
        frame = ArcadeFrame("fight", (1,), 87, (8.0, 32.0), (73, 49), label=("Ryu", "Ken"))
        active = Menu(game=4, mode="Arcade", local=True, in_game=True)
        self.controls.observe(active, 1.0)
        sample = (self.controls.request, 1.01, frame)
        self.controls.guest(sample, 1.01)
        self.assertIn("Ryu health 73 percent", self.controls.cues.status())
        self.assertTrue(self.controls.cues.beep_due(1.01))

        self.controls.observe(Menu("Pause Menu", "Resume", game=4, mode="Arcade", local=True), 1.02)
        self.assertIsNone(self.controls.request)
        self.assertEqual(self.controls.cues.status(), "Combat information unavailable.")
        self.assertFalse(self.controls.cues.beep_due(1.02))

        self.controls.observe(active, 1.03)
        self.controls.guest(sample, 1.03)
        self.assertEqual(self.controls.cues.status(), "Combat information unavailable.")
        self.controls.guest((self.controls.request, 1.04, frame), 1.40)
        self.assertEqual(self.controls.cues.status(), "Combat information unavailable.")

        self.controls.observe(Menu(game=4, mode="Arcade", in_game=True), 1.41)
        self.assertIsNone(self.controls.request)
        self.controls.observe(Menu(game=4, mode="Ranked", local=True, in_game=True), 1.42)
        self.assertIsNone(self.controls.request)

    def test_mvc2_memory_frame_is_used_as_combat(self):
        from mvcfc_access.native_host import F7

        self.controls.observe(Menu(game=5, mode="Training", local=True, in_game=True), 1.0)
        frame = Mvc2Frame((0.0, 40.0), (77, 94), ("Cyclops", "Storm"), (2, 1, 2, 3), 8,
                          timer=99, meter=(2.0, 1.0))
        self.controls.guest((self.controls.request, 1.1, frame), 1.1)
        self.controls.hotkeys(1.2, {F7})
        self.assertEqual(self.speech.messages, [
            "Cyclops health 77 percent. Storm health 94 percent. You are on the left. Hyper combo gauge 2.",
        ])

    def test_punisher_movement_speaks_once_per_sequence_and_can_repeat_during_the_blink(self):
        from mvcfc_access.native_host import F8

        active = Menu(game=6, mode="Arcade", local=True, in_game=True)
        self.controls.observe(active, 1.0)
        request = self.controls.request
        still = ArcadeFrame("stage", (), 30)
        right = ArcadeFrame("stage", (), 30, movement_prompt="Go right.", movement_visible=True)
        gap = ArcadeFrame("stage", (), 30, movement_prompt="Go right.")
        left = ArcadeFrame("navigation", (), None, movement_prompt="Go left.", movement_visible=True)
        self.controls.guest((request, 1.1, gap), 1.1)
        self.assertEqual(self.speech.messages, [])
        self.controls.guest((request, 1.2, right), 1.2)
        self.controls.guest((request, 1.9, gap), 1.9)
        self.controls.guest((request, 2.0, right), 2.0)
        self.assertEqual(self.speech.messages, ["Go right."])

        self.controls.guest((request, 2.1, gap), 2.1)
        self.controls.hotkeys(2.15, {F8})
        self.controls.guest((request, 3.3, still), 3.3)
        self.controls.hotkeys(3.3, set())
        self.controls.hotkeys(3.35, {F8})
        self.controls.guest((request, 4.5, right), 4.5)
        self.controls.guest((request, 5.5, still), 5.5)
        self.controls.guest((request, 6.0, left), 6.0)
        self.assertIsNone(self.controls.cues.view)
        self.assertEqual(self.speech.messages, ["Go right.", "Go right.", "No movement prompt.",
                                               "Go right.", "Go left."])

    def test_punisher_movement_clears_on_pause_and_expired_samples(self):
        from mvcfc_access.native_host import F8

        active = Menu(game=6, mode="Arcade", local=True, in_game=True)
        self.controls.observe(active, 1.0)
        frame = ArcadeFrame("stage", (), 30, movement_prompt="Go right.", movement_visible=True)
        request = self.controls.request
        self.controls.guest((request, 1.1, frame), 1.1)
        self.controls.observe(Menu("Pause Menu", "Resume", game=6, mode="Arcade", local=True), 1.2)
        self.controls.hotkeys(1.3, {F8})
        self.controls.observe(active, 1.4)
        self.controls.guest((request, 1.45, frame), 1.45)
        self.controls.hotkeys(1.5, set())
        self.controls.hotkeys(1.55, {F8})

        self.controls.guest((self.controls.request, 2.6, frame), 2.6)
        self.assertEqual(self.speech.messages[-1], "Screen information unavailable.")
        self.controls.guest((self.controls.request, 3.1, frame), 3.1)
        self.controls.hotkeys(3.4, set())
        self.controls.hotkeys(3.5, {F8})
        self.assertEqual(self.speech.messages, ["Go right.", "Pause Menu. Resume.", "Pause Menu. Resume.",
                                               "Screen information unavailable.", "Go right.",
                                               "Screen information unavailable."])

    def test_character_selection_repeats_only_while_sample_is_fresh(self):
        from mvcfc_access.native_host import F8

        self.controls.observe(Menu(game=2, mode="Arcade", local=True, in_game=True), 1.0)
        sample = (self.controls.request, 1.1, ArcadeFrame("select", (), None, label=("Ryu", "")))
        self.controls.guest(sample, 1.1)
        self.controls.guest(sample, 1.2)
        self.controls.hotkeys(1.2, {F8})
        self.controls.guest(sample, 1.5)
        self.controls.hotkeys(1.5, set())
        self.controls.hotkeys(1.6, {F8})
        self.assertEqual(self.speech.messages, ["Character Select. Player 1. Ryu.",
                                               "Character Select. Player 1. Ryu.",
                                               "Screen information unavailable."])

    def test_back_to_a_picker_reannounces_the_same_highlight(self):
        active = Menu(game=2, mode="Arcade", local=True, in_game=True)
        selection = ArcadeFrame("select", (), None, label=("Ryu", "Ken"))
        self.controls.observe(active, 1.0)
        old_request = self.controls.request
        self.controls.guest((old_request, 1.1, selection), 1.1)
        self.controls.observe(Menu("Pause Menu", "Resume"), 1.2)
        self.controls.observe(active, 1.3)
        self.controls.guest((old_request, 1.31, selection), 1.31)
        self.controls.guest((self.controls.request, 1.4, selection), 1.4)
        self.assertEqual(self.speech.messages, ["Character Select. Player 1. Ryu. Player 2. Ken.",
                                               "Pause Menu. Resume.",
                                               "Character Select. Player 1. Ryu. Player 2. Ken."])

    def test_selection_movement_does_not_repeat_an_unchanged_other_side(self):
        active = Menu(game=2, mode="Arcade", local=True, in_game=True)
        first = ArcadeFrame("select", (), None, label=("Ryu", "Ken"))
        moved = ArcadeFrame("select", (), None, label=("Wolverine", "Ken"))
        self.controls.observe(active, 1.0)
        self.controls.guest((self.controls.request, 1.1, first), 1.1)
        self.controls.guest((self.controls.request, 1.2, moved), 1.2)
        self.assertEqual(self.speech.messages[-1], "Wolverine.")

    def test_return_to_same_options_row_after_transition(self):
        options = Menu("Options", "Music")
        self.controls.observe(options, 1.0)
        self.controls.observe(None, 1.10)
        self.controls.observe(None, 1.13)
        self.controls.observe(options, 1.18)
        self.assertEqual(self.speech.messages, ["Options. Music."] * 2)

    def test_existing_toggle_shortcuts(self):
        from mvcfc_access.native_host import F5, F6, F7, F8, F9

        self.controls.hotkeys(1.0, {F5})
        self.controls.hotkeys(1.1, {F6})
        self.controls.hotkeys(1.2, {F7}, ctrl=True)
        self.controls.hotkeys(1.3, {F8}, ctrl=True)
        self.controls.hotkeys(1.4, {F9})
        self.assertEqual(self.speech.messages, [
            "Tracking player 2.", "Distance beep off.", "Health announcements off.",
            "Automatic menu speech off.", "Side announcements off.",
        ])
        self.assertEqual(self.controls.cues.player, 1)
        self.assertFalse(self.controls.cues.beacon_on)
        self.assertFalse(self.controls.cues.health_on)
        self.assertFalse(self.controls.auto_menu)
        self.assertFalse(self.controls.cues.side_on)


if __name__ == "__main__":
    unittest.main()
