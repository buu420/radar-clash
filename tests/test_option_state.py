from struct import pack_into
import unittest

from mvcfc_access.option_state import (
    CREDITS, MUSIC, NETWORK, OPTION_SIZES, OPTIONS, PC, SYSTEM, OptionReader, clean,
)

IMAGE = 0x140000000
GUI = 0x30000000
STRING = 0x31000000

CATALOG = {
    0: "Japanese [jp]", 1: "English [en]", 5: "Spanish (Spain) [es-ES]",
    41: "Options", 164: "Default", 165: "Reset to default settings.",
    166: "System", 167: "Music", 168: "Network", 169: "PC Settings", 170: "Credits",
    171: "Change various in-game settings.", 172: "Change various sound-related settings.",
    173: "Configure your network settings.", 174: "Adjust PC-specific settings.", 175: "View the game's credits.",
    176: "Language", 177: "Choose the display language for system messages.", 178: "Data Collection",
    179: "Decline", 180: "Agree", 181: "Change data sharing settings.", 184: "Privacy Policy",
    185: "Read the privacy policy.", 186: "Music Volume", 187: "Sound Effects Volume", 188: "Announcer Volume",
    189: "Game Volume", 190: "Challenger Jingle", 191: "Original Select", 192: "Remix",
    193: "Adjust the volume of background music.", 194: "Adjust the volume of sound effects.",
    195: "Adjust the volume of lines spoken by the in-game announcer.",
    196: "Adjust the overall volume within each game in the collection.",
    197: "Set the type of music jingle that plays when a new challenger appears.",
    198: "Microphone", 199: "Off", 200: "On", 201: "Adjust your microphone settings.",
    202: "Voice Chat Volume", 203: "Adjust the volume of voice chat.", 204: "Input Delay",
    205: "Set the multiplayer input delay.", 207: "Connection Strength", 208: "Any", 209: "2+", 210: "3+",
    211: "4+", 212: "5", 213: "Select a connection strength.", 214: "Resolution", 215: "Display",
    216: "Windowed", 217: "Borderless Windowed", 218: "Fullscreen", 219: "Change the resolution.",
    220: "Change the display mode.", 320: "<SIZE 58><ICON CANCEL></SIZE>Back",
    321: "<SIZE 58><ICON DECIDE></SIZE>Confirm <SIZE 58><ICON CANCEL></SIZE>Back",
    416: "Do you want to keep the current settings?\r\n(Reverting to previous settings in %d seconds.)",
    495: "Menu Button", 496: "Change the button used to open the in-game menu.", 497: "Start Button",
    498: "Change the start button for each game.", 499: "Coin Button",
    500: "Change the coin button for each game. (Restarts the match in training mode.)",
    913: "On", 914: "Off", 937: "VSync", 938: "Adjust vertical sync settings.",
    2679: "<SIZE 58><ICON BTN_X></SIZE> Change Long Press Time", 2680: "(Hold for 1 second)",
    2681: "(Hold for 2 seconds)", 2682: "(Hold for 3 seconds)",
}
TABLES = (
    (0xA5A6D8, (166, 167, 168, 169, 170)), (0xA5A6F0, (171, 172, 173, 174, 175)),
    (0xA5A710, (186, 187, 188, 189, 190, 164)), (0xA5A728, (193, 194, 195, 196, 197, 165)),
    (0xA5A750, (176, 495, 497, 499, 178, 164)), (0xA5A768, (177, 496, 498, 500, 181, 165, 185)),
    (0xA5A788, (320, 321)), (0xA5A790, (289, 290, 298, 295, 299, 296, 300, 297)),
    (0xA5A698, (214, 215, 937, 164)), (0xA5A6A8, (219, 220, 938, 165)), (0xA5A6B8, (216, 217, 218)),
    (0xA5A6C8, (914, 913)),
)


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


def unit(kind, state=1):
    data = bytearray(OPTION_SIZES[kind])
    pack_into("<Q", data, 0, IMAGE + kind)
    pack_into("<I", data, 0x10, 0xCA)
    data[8] = state
    return data


def ints(data, at, *values):
    pack_into(f"<{len(values)}i", data, at, *values)


class OptionStateTests(unittest.TestCase):
    def setUp(self):
        self.memory = Memory()
        for offset, values in TABLES:
            ints(self.memory.add(IMAGE + offset, 4 * len(values)), 0, *values)
        self.reader = OptionReader(self.memory, CATALOG)

    def read(self, **units):
        return self.reader.read({kind: bytes(data) for kind, data in units.items()})

    def test_root_reports_the_highlighted_submenu_and_its_help(self):
        root = unit(OPTIONS)
        ints(root, 0x330, 1, 5)
        view = self.reader.read({OPTIONS: bytes(root)})
        self.assertEqual((view.title, view.focus), ("Options", "Music"))
        self.assertEqual(view.visible, ("System", "Music", "Network", "PC Settings", "Credits"))
        self.assertEqual(view.help, "Change various sound-related settings.")

    def test_child_screen_owns_focus_and_transitions_stay_silent(self):
        root = unit(OPTIONS, state=3)
        ints(root, 0x330, 1, 5)
        music = unit(MUSIC, state=0)
        ints(music, 0x330, 0, 6)
        ints(music, 0x358, 7, 10, 1, 10, 1)
        ints(music, 0x378, 11, 11, 11, 11, 2, 1)
        self.assertIsNone(self.reader.read({OPTIONS: bytes(root), MUSIC: bytes(music)}))
        self.assertIsNone(self.reader.read({OPTIONS: bytes(root)}))
        music[8] = 1
        view = self.reader.read({OPTIONS: bytes(root), MUSIC: bytes(music)})
        self.assertEqual((view.title, view.focus), ("Music", "Music Volume. 7 of 10"))
        self.assertEqual(view.visible[1:], ("Sound Effects Volume. 10 of 10", "Announcer Volume. 1 of 10",
                                            "Game Volume. 10 of 10", "Challenger Jingle. Remix", "Default"))
        ints(music, 0x330, 5)
        view = self.reader.read({MUSIC: bytes(music)})
        self.assertEqual((view.focus, view.help), ("Default", "Reset to default settings."))
        root[8] = 1
        music[8] = 4
        reopened = self.reader.read({OPTIONS: bytes(root), MUSIC: bytes(music)})
        self.assertEqual((reopened.title, reopened.focus), ("Options", "Music"))

    def test_system_reads_language_buttons_hold_time_and_data_collection(self):
        system = unit(SYSTEM)
        ints(system, 0x330, 1, 6)
        ints(system, 0x338, 5, 0, 2, 7, 1, 0)
        ints(system, 0x378, 14, 8, 8, 8, 2, 1)
        ints(system, 0x3FC, 1, 2)
        view = self.reader.read({SYSTEM: bytes(system)})
        self.assertEqual(view.title, "System")
        self.assertEqual(view.focus, "Menu Button. Start (Hold for 2 seconds)")
        self.assertEqual(view.visible, ("Language. Spanish (Spain)", "Menu Button. Start (Hold for 2 seconds)",
                                        "Start Button. Left bumper", "Coin Button. Right stick click",
                                        "Data Collection. Agree", "Default"))
        self.assertEqual(view.help, "Change the button used to open the in-game menu.")
        self.assertEqual(view.hints, "X Change Long Press Time Back")

    def test_system_shows_privacy_policy_when_data_collection_was_never_answered(self):
        system = unit(SYSTEM)
        ints(system, 0x330, 4, 6)
        ints(system, 0x338, 1, 0, 1, 2, 0, 0)
        ints(system, 0x378, 14, 8, 8, 8, 1, 1)
        ints(system, 0x3FC, 0, 0)
        view = self.reader.read({SYSTEM: bytes(system)})
        self.assertEqual((view.focus, view.help, view.hints),
                         ("Privacy Policy", "Read the privacy policy.", "Confirm Back"))

    def test_system_consent_and_policy_children_leave_focus_to_their_readers(self):
        system = unit(SYSTEM, state=3)
        ints(system, 0x330, 4, 6)
        ints(system, 0x378, 14, 8, 8, 8, 2, 1)
        self.assertIsNone(self.reader.read({SYSTEM: bytes(system)}))

    def test_network_follows_the_row_table_the_screen_built(self):
        network = unit(NETWORK)
        ints(network, 0x330, 0, 2, 5)
        ints(network, 0x33C, 0, 1, 2, 3, 4)
        ints(network, 0x35C, 1, 10, 2, 3, 0)
        ints(network, 0x37C, 2, 11, 11, 5, 1)
        ints(network, 0x3BC, 198, 202, 204, 207, 164)
        ints(network, 0x3DC, 201, 203, 205, 213, 165)
        view = self.reader.read({NETWORK: bytes(network)})
        self.assertEqual((view.title, view.focus, view.help), ("Network", "Input Delay. 2 of 10",
                                                               "Set the multiplayer input delay."))
        self.assertEqual(view.visible, ("Microphone. On", "Voice Chat Volume. 10 of 10", "Input Delay. 2 of 10",
                                        "Connection Strength. 4+", "Default"))
        ints(network, 0x3BC, 202)  # a label that does not match the row type is not trusted
        self.assertIsNone(self.reader.read({NETWORK: bytes(network)}))

    def test_network_lobby_variant_has_two_rows(self):
        network = unit(NETWORK)
        ints(network, 0x330, 2, 1, 2)
        ints(network, 0x33C, 2, 4)
        ints(network, 0x35C, 5, 0)
        ints(network, 0x37C, 11, 1)
        ints(network, 0x3BC, 204, 164)
        ints(network, 0x3DC, 205, 165)
        view = self.reader.read({NETWORK: bytes(network)})
        self.assertEqual((view.focus, view.visible), ("Default", ("Input Delay. 5 of 10", "Default")))

    def test_pc_settings_reads_the_displayed_resolution_string(self):
        pc = unit(PC)
        ints(pc, 0x330, 0, 4)
        ints(pc, 0x338, 6, 1, 0)
        ints(pc, 0x358, 26, 3, 2)
        ints(pc, 0x378, 2, 0, 0)
        pack_into("<Q", pc, 0x3D8 + 8 * 6, STRING)
        self.memory.add(STRING, 32)[:12] = b"1920 x 1080\0"
        view = self.reader.read({PC: bytes(pc)})
        self.assertEqual((view.title, view.focus), ("PC Settings", "Resolution. 1920 x 1080"))
        self.assertEqual(view.visible[1:], ("Display. Borderless Windowed", "VSync. Off", "Default"))
        pack_into("<Q", pc, 0x3D8 + 8 * 6, 0)
        self.assertIsNone(self.reader.read({PC: bytes(pc)}))

    def test_credits_name_the_screen_only(self):
        view = self.reader.read({CREDITS: bytes(unit(CREDITS))})
        self.assertEqual((view.title, view.focus, view.help), ("Credits", "", "View the game's credits."))

    def test_out_of_range_values_are_not_announced(self):
        music = unit(MUSIC)
        ints(music, 0x330, 0, 6)
        ints(music, 0x358, 11, 10, 1, 10, 1)
        ints(music, 0x378, 11, 11, 11, 11, 2, 1)
        self.assertIsNone(self.reader.read({MUSIC: bytes(music)}))
        system = unit(SYSTEM)
        ints(system, 0x330, 0, 6)
        ints(system, 0x338, 1, 8, 2, 3, 0, 0)
        ints(system, 0x378, 14, 8, 8, 8, 2, 1)
        ints(system, 0x3FC, 1)
        self.assertIsNone(self.reader.read({SYSTEM: bytes(system)}))
        root = unit(OPTIONS)
        ints(root, 0x330, 5, 5)
        self.assertIsNone(self.reader.read({OPTIONS: bytes(root)}))

    def test_unexpected_label_tables_disable_the_reader(self):
        pack_into("<i", self.memory.blocks[IMAGE + 0xA5A750], 4, 501)
        root = unit(OPTIONS)
        ints(root, 0x330, 0, 5)
        self.assertIsNone(OptionReader(self.memory, CATALOG).read({OPTIONS: bytes(root)}))

    def test_unreadable_tables_are_checked_again_later(self):
        memory = Memory()
        reader = OptionReader(memory, CATALOG)
        root = unit(OPTIONS)
        ints(root, 0x330, 2, 5)
        self.assertIsNone(reader.read({OPTIONS: bytes(root)}))
        memory.blocks = self.memory.blocks
        self.assertEqual(reader.read({OPTIONS: bytes(root)}).focus, "Network")

    def test_keep_settings_dialog_uses_the_live_countdown(self):
        pack_into("<Q", self.memory.add(IMAGE + 0x2EBBF18, 8), 0, GUI)
        pack_into("<i", self.memory.add(GUI, 0x280), 0x26C, 12)
        self.assertEqual(self.reader.dialog_text(416),
                         "Do you want to keep the current settings? (Reverting to previous settings in 12 seconds.)")
        self.assertIsNone(self.reader.dialog_text(273))

    def test_clean_keeps_action_words_and_names_buttons(self):
        self.assertEqual(clean(CATALOG[321]), "Confirm Back")
        self.assertEqual(clean(CATALOG[2679]), "X Change Long Press Time")


if __name__ == "__main__":
    unittest.main()
