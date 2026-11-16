from pathlib import Path
from struct import pack_into
import unittest

from mvcfc_access.native_state import NativeMenuReader

ROOT = 0x20000000
MAIN = 0x21000000
DIALOG = 0x22000000
CONTEXT = 0x23000000
AREA = 0x24000000
ACTIVE = 0x25000000
EMU = 0x26000000
PAUSE = 0x27000000
IMAGE = 0x140000000


class Memory:
    module_base = IMAGE

    def __init__(self):
        self.blocks = {}

    def add(self, address, length):
        data = bytearray(length)
        self.blocks[address] = data
        return data

    def read(self, address, length):
        for start, data in self.blocks.items():
            offset = address - start
            if 0 <= offset <= len(data) - length:
                return bytes(data[offset:offset + length])
        return b""


class MenuStateTests(unittest.TestCase):
    def setUp(self):
        self.memory = Memory()
        manager = self.memory.add(ROOT, 0x600)
        pack_into("<Q", self.memory.add(IMAGE + 0x2EBBDF0, 8), 0, ROOT)
        pack_into("<Q", self.memory.add(IMAGE + 0xACD3A8, 8), 0, CONTEXT)
        self.memory.add(CONTEXT, 0xD0500)
        pack_into("<i", self.memory.blocks[CONTEXT], 0xD0240, 3)
        self.memory.add(IMAGE + 0x8E9030, 34)[:] = b"ui\\1_menu\\12_mainMenu\\main_menu_2\0"
        pack_into("<Q", manager, 0x4D8, MAIN)
        self.main = self.memory.add(MAIN, 0x400)
        pack_into("<Q", self.main, 0, IMAGE + 0x8E8E80)
        pack_into("<I", self.main, 0x10, 0xC2)
        self.main[8] = 6
        pack_into("<ii", self.main, 0x330, 0, 6)
        self.reader = NativeMenuReader(self.memory, catalog={
            36: "Main Menu", 37: "Offline Play", 38: "Online Play", 39: "Museum",
            40: "Fighter Awards", 41: "Options", 42: "Quit", 902: "Enter Your Age",
            244: "Pause Menu", 245: "Resume", 248: "Move List", 251: "Quit",
            29: "Agree", 30: "Decline", 31: "Privacy Policy",
            899: "Data processing for the purpose of analysis\nConsent is optional.",
            900: "You can change this in Options.",
            164: "Default", 166: "System", 167: "Music", 168: "Network", 169: "PC Settings",
            170: "Credits", 186: "Music Volume", 187: "Sound Effects Volume", 188: "Announcer Volume",
            189: "Game Volume", 190: "Challenger Jingle", 191: "Original Select", 192: "Remix",
            841: "Gallery", 842: "Music", 843: "Game Select", 854: "Fighter Awards (Challenges)",
            1977: "To Me, My X-Men!", 1978: "Play X-Men: Children of the Atom.", 867: "Completed",
            516: "Display & Sound Settings", 522: "Display Filter", 524: "Type %d", 523: "None",
            2380: "01. Title: Back to the Age of Heroes", 2381: "02. Game Select: Revelry Retreat",
        })

    def test_menu_uses_the_current_focus_from_the_live_object(self):
        self.assertEqual(self.reader.read().focus, "Offline Play")
        pack_into("<i", self.main, 0x330, 1)
        view = self.reader.read()
        self.assertEqual(view.focus, "Online Play")
        self.assertFalse(view.in_game)

    def ui_unit(self, address, kind, group, size, state):
        data = self.memory.add(address, size)
        pack_into("<QI", data, 0, IMAGE + kind, state)
        pack_into("<I", data, 0x10, group * 8 + 2)
        pack_into("<Q", self.memory.blocks[ROOT], 0x58 + group * 0x30, address)
        return data

    def test_museum_back_uses_the_parent_highlight_even_when_child_still_exists(self):
        pack_into("<i", self.memory.blocks[CONTEXT], 0xD0240, 8)
        pack_into("<i", self.memory.blocks[CONTEXT], 0xD0320, 2)
        museum = self.ui_unit(MAIN, 0x8E9500, 0x18, 0x350, 1)
        pack_into("<ii", museum, 0x330, 0, 2)
        self.assertEqual((self.reader.read().title, self.reader.read().focus), ("Museum", "Gallery"))
        museum[8] = 4
        gallery = self.ui_unit(DIALOG, 0x8E9718, 0x19, 0x340, 1)
        pack_into("<Q", museum, 0x2B0, DIALOG)
        pack_into("<iii", gallery, 0x330, 0, 2, 8)
        self.assertEqual((self.reader.read().title, self.reader.read().focus), ("Gallery", "Marvel Super Heroes"))
        museum[8] = 1
        self.assertEqual((self.reader.read().title, self.reader.read().focus), ("Museum", "Gallery"))

    def test_fighter_awards_reads_the_highlight_and_visible_completion(self):
        self.main[8] = 8
        pack_into("<i", self.main, 0x330, 3)
        awards = self.ui_unit(DIALOG, 0x8E3C28, 0x19, 0x590, 2)
        pack_into("<Q", self.main, 0x2B0, DIALOG)
        pack_into("<ii", awards, 0x354, 0, 40)
        pack_into("<i", awards, 0x35C, 2)
        view = self.reader.read()
        self.assertEqual(view.title, "Fighter Awards (Challenges)")
        self.assertEqual(view.focus, "To Me, My X-Men! Completed")
        self.assertIn("Play X-Men: Children of the Atom.", view.visible)

    def test_museum_music_uses_the_scrolled_track_and_returns_to_the_album(self):
        context = self.memory.blocks[CONTEXT]
        pack_into("<i", context, 0xD0240, 8)
        pack_into("<i", context, 0xD0320, 2)
        museum = self.ui_unit(MAIN, 0x8E9500, 0x18, 0x350, 5)
        music = self.ui_unit(DIALOG, 0x8E9950, 0x19, 0x5A0, 6)
        player = self.ui_unit(PAUSE, 0x8ED828, 0x1A, 0x5B0, 1)
        pack_into("<Q", museum, 0x2B0, DIALOG)
        pack_into("<Q", music, 0x2B0, PAUSE)
        pack_into("<2i", music, 0x334, 0, 8)
        pack_into("<3i", player, 0x33C, 1, 0, 9)
        pack_into("<2H", player, 0x370, 0, 1)
        self.assertEqual(self.reader.read().focus, "02. Game Select: Revelry Retreat")
        music[8] = 1
        self.assertTrue(self.reader.read().focus.startswith("MARVEL vs. CAPCOM Fighting Collection"))

    def test_age_entry_uses_live_digits_and_cursor(self):
        self.main[8] = 1
        pack_into("<Q", self.main, 0x2B0, DIALOG)
        dialog = self.memory.add(DIALOG, 0x370)
        pack_into("<Q", dialog, 0, IMAGE + 0x8E7390)
        pack_into("<I", dialog, 0x10, 0xCA)
        dialog[8] = 1
        pack_into("<iii", dialog, 0x330, 2, 2, 4)
        pack_into("<ii", dialog, 0x350, 1, 2)
        view = self.reader.read()
        self.assertEqual(view.title, "Enter Your Age")
        self.assertEqual(view.focus, "Age digits 2 and 4, second digit selected")

    def test_unsupported_scene_has_no_game_state(self):
        pack_into("<i", self.memory.blocks[CONTEXT], 0xD0240, 11)
        self.assertIsNone(self.reader.read())

    def test_consent_only_names_the_choices_when_the_game_enables_them(self):
        self.main[8] = 2
        pack_into("<Q", self.main, 0x2B0, DIALOG)
        consent = self.memory.add(DIALOG, 0x350)
        pack_into("<Q", consent, 0, IMAGE + 0x8E6A18)
        pack_into("<I", consent, 0x10, 0xCA)
        consent[8] = 1
        pack_into("<ii", consent, 0x340, 0, 3)
        view = self.reader.read()
        self.assertEqual(view.title, "Data processing for the purpose of analysis")
        self.assertEqual(view.visible, ("Consent is optional. You can change this in Options.",))
        consent[0x348] = 1
        self.assertEqual(self.reader.read().focus, "Privacy Policy")
        pack_into("<i", consent, 0x340, 2)
        self.assertEqual(self.reader.read().focus, "Decline")

    def test_options_prefers_the_active_child_and_reads_the_music_setting_value(self):
        self.reader.options._verified = True  # table validation is covered in test_option_state
        pack_into("<i", self.memory.blocks[CONTEXT], 0xD0240, 9)
        pack_into("<Q", self.main, 0, IMAGE + 0x8EAA88)
        self.main[8] = 1
        pack_into("<ii", self.main, 0x330, 1, 5)
        self.assertEqual(self.reader.read().focus, "Music")
        self.main[8] = 3
        pack_into("<Q", self.memory.blocks[ROOT], 0x508, DIALOG)
        child = self.memory.add(DIALOG, 0x3C0)
        pack_into("<Q", child, 0, IMAGE + 0x8EAC98)
        pack_into("<I", child, 0x10, 0xCA)
        child[8] = 1
        pack_into("<ii", child, 0x330, 1, 6)
        pack_into("<i", child, 0x35C, 7)
        pack_into("<5i", child, 0x378, 11, 11, 11, 11, 2)
        view = self.reader.read()
        self.assertEqual((view.title, view.focus), ("Music", "Sound Effects Volume. 7 of 10"))
        pack_into("<i", child, 0x35C, 6)
        self.assertEqual(self.reader.read().focus, "Sound Effects Volume. 6 of 10")

    def game(self):
        context = self.memory.blocks[CONTEXT]
        pack_into("<i", context, 0xD0240, 4)
        pack_into("<i", context, 0x1AC, 5)
        pack_into("<Q", self.memory.add(IMAGE + 0x2EBC0A0, 8), 0, AREA)
        area = self.memory.add(AREA, 0x7088)
        pack_into("<Q", area, 0, IMAGE + 0x9279E0)
        pack_into("<iQQ", area, 0x703C, 1, 0, ACTIVE)
        active = self.memory.add(ACTIVE, 0xB0)
        pack_into("<Q", active, 0, IMAGE + 0x8DD460)
        active[0x38] = 1
        pack_into("<Q", self.memory.add(IMAGE + 0xACD3A0, 8), 0, EMU)
        emu = self.memory.add(EMU, 0x850)
        pack_into("<i", emu, 8, 5)
        pack_into("<i", emu, 0x828, 1)
        pause = self.memory.add(PAUSE, 0x3C0)
        pack_into("<Q", self.memory.blocks[ROOT], 0xE8, PAUSE)
        pack_into("<Q", pause, 0, IMAGE + 0x8EB750)
        pack_into("<I", pause, 0x10, 0x1A)
        return context, area, emu, pause

    def test_loaded_offline_game_stops_combat_while_pause_cursor_changes(self):
        _, _, emu, pause = self.game()
        view = self.reader.read()
        self.assertEqual((view.game, view.mode, view.in_game), (5, "Training", True))
        pack_into("<i", emu, 0x77C, 1)
        self.assertIsNone(self.reader.read())
        pause[8] = 2
        pack_into("<i", pause, 0x39C, 5)
        pack_into("<iiiiiiii", pause, 0x330, 0, 1, 0, 3, 0, 1, 3, 13)
        view = self.reader.read()
        self.assertEqual((view.title, view.focus, view.visible, view.in_game),
                         ("Pause Menu", "Resume", ("Resume", "Move List", "Quit"), False))
        pack_into("<i", pause, 0x338, 1)
        self.assertEqual(self.reader.read().focus, "Move List")
        pause[8] = 4  # a child view has focus
        self.assertIsNone(self.reader.read())

    def test_loaded_title_does_not_imply_local_play(self):
        context, area, emu, _ = self.game()
        for target, offset, value, original in (
            (context, 0xD0240, 1, 4),     # attract
            (context, 0xD0240, 7, 4),     # online match scene
            (context, 0xD0320, 1, 0),     # online origin
            (context, 0x1AC, 4, 5),      # stale emulator with different game
            (emu, 0x7B4, 1, 0),          # online emulator
            (emu, 0x7F8, 1, 0),          # replay
            (area, 0x7040, 0x1234, 0),   # pending transition
        ):
            with self.subTest(offset=offset, value=value):
                pack_into("<i", target, offset, value)
                self.assertIsNone(self.reader.read())
                pack_into("<i", target, offset, original)

    def test_pause_reads_the_current_settings_value_and_restores_its_parent(self):
        _, _, _, pause = self.game()
        pause[8] = 11
        pack_into("<i", pause, 0x39C, 5)
        child = self.ui_unit(DIALOG, 0x8E9DB0, 0x19, 0x420, 1)
        pack_into("<Q", pause, 0x2B0, DIALOG)
        pack_into("<iii", child, 0x330, 0, 1, 1)
        pack_into("<i", child, 0x358, 522)
        pack_into("<i", child, 0x398, 2)
        pack_into("<i", child, 0x3B8, 9)
        view = self.reader.read()
        self.assertEqual((view.title, view.focus, view.in_game),
                         ("Display & Sound Settings", "Display Filter. Type 2", False))
        pack_into("<i", child, 0x398, 0)
        self.assertEqual(self.reader.read().focus, "Display Filter. None")
        pause[8] = 2
        pack_into("<iiiiii", pause, 0x330, 0, 1, 0, 1, 0, 5)
        self.assertEqual((self.reader.read().title, self.reader.read().focus),
                         ("Pause Menu", "Display & Sound Settings"))

    def test_basic_moves_reads_start_and_a_held_direction_as_distinct_commands(self):
        from mvcfc_access.native_host import menu_text

        _, _, _, pause = self.game()
        pause[8] = 9
        pack_into("<i", pause, 0x39C, 5)
        pack_into("<Q", pause, 0x2B0, DIALOG)
        moves = self.ui_unit(DIALOG, 0x8E5380, 0x19, 0x530, 1)
        pack_into("<i", moves, 0x330, 5)
        pack_into("<2i", moves, 0x348, 1, 2)
        pack_into("<2i", moves, 0x354, 0, 1)
        pack_into("<2i", moves, 0x414, 0, 2)
        self.reader.catalog.update({840: "Basic Moves", 3001: "Start Game", 3002: "Charge Down"})
        records = IMAGE + 0xA55000
        pack_into("<Q", self.memory.add(IMAGE + 0xA58D38 + 5 * 8, 8), 0, records)
        moves_data = self.memory.add(records, 24)
        pack_into("<iH", moves_data, 4, 3001, 0)
        pack_into("<iH", moves_data, 16, 3002, 1)
        start_command, charge_command = IMAGE + 0xA53000, IMAGE + 0xA53100
        pack_into("<2Q", self.memory.add(IMAGE + 0xA578F0, 16), 0, start_command, charge_command)
        self.memory.add(start_command, 48)[0] = 50
        self.memory.add(charge_command, 48)[0] = 15

        view = self.reader.read()
        self.assertEqual(menu_text(view), "Move List. Basic Moves. Start Game. Start.")
        self.assertEqual(menu_text(view, expanded=True),
                         "Move List. Basic Moves. Start Game. Start. Charge Down. hold down. 1 to 2 of 2.")

    def test_move_list_speaks_conditions_button_chords_and_shortcuts(self):
        _, _, _, pause = self.game()
        pause[8] = 9
        pack_into("<i", pause, 0x39C, 5)
        pack_into("<Q", pause, 0x2B0, DIALOG)
        moves = self.ui_unit(DIALOG, 0x8E5380, 0x19, 0x530, 1)
        pack_into("<i", moves, 0x330, 5)
        pack_into("<2i", moves, 0x348, 1, 2)
        pack_into("<2i", moves, 0x414, 0, 1)
        self.reader.catalog.update({
            840: "Basic Moves", 3001: "Combo", 3002: "After <ICON C_LP> hits",
            3003: "(Uses Gauge)", 1140: "<ICON C_EX>Hyper Combo",
        })
        record, command = IMAGE + 0xA55000, IMAGE + 0xA53000
        pack_into("<Q", self.memory.add(IMAGE + 0xA58D38 + 5 * 8, 8), 0, record)
        data = self.memory.add(record, 12)
        data[2] = 0x24  # Back and the Hyper Combo button.
        command_index = 558
        pack_into("<iHBB", data, 4, 3001, command_index, 1, 1)
        pack_into("<Q", self.memory.add(IMAGE + 0xA578F0 + command_index * 8, 8), 0, command)
        self.memory.add(command, 48)[:2] = bytes((57, 58))
        pack_into("<i", self.memory.add(IMAGE + 0xA58AD4, 4), 0, 3002)
        pack_into("<i", self.memory.add(IMAGE + 0xA58C54, 4), 0, 3003)

        self.assertEqual(self.reader.read().focus,
                         "Combo. After light punch hits. assist 1 plus assist 2. (Uses Gauge). "
                         "Shortcut. back plus Hyper Combo button")
