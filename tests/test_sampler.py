import unittest
from struct import pack, pack_into
from unittest.mock import patch

from mvcfc_access.arcade import ArcadeFrame
from mvcfc_access.mvc2 import Mvc2Frame
from mvcfc_access.sampler import Sampler, read_collection_cps


class CollectionProcess:
    module_base = 0x140000000

    def read(self, address, length):
        raise AssertionError("MvC2 memory should be read through the direct reader")

    def regions(self):
        raise AssertionError("The native MvC2 path should not scan for reference guest RAM")


def mvc2_frame(counter):
    return Mvc2Frame((10.0, 50.0), (80, 60), ("Ryu", "Storm"), (2, 1, 2, 3), counter)


class SamplerTests(unittest.TestCase):
    def test_a_stationary_selector_is_available_until_its_native_screen_exits(self):
        sampler = Sampler(CollectionProcess())
        sampler.reset(2)
        selection = ArcadeFrame("select", (7,), None, label=("Ryu", ""))
        with patch("mvcfc_access.sampler.read_collection_cps", side_effect=[selection, selection, None]):
            self.assertEqual(sampler.read(1.00), selection)
            self.assertEqual(sampler.read(8.00), selection)
            self.assertIsNone(sampler.read(8.03))

    def test_native_mvc2_uses_direct_state_after_motion_and_expires_when_frozen(self):
        sampler = Sampler(CollectionProcess())
        sampler.reset(5)
        first, second = mvc2_frame(1), mvc2_frame(2)
        with patch("mvcfc_access.mvc2.read_collection_mvc2",
                   side_effect=[first, first, second, second, second]):
            self.assertIsNone(sampler.read(1.00))
            self.assertIsNone(sampler.read(1.05))
            self.assertEqual(sampler.read(1.10), second)
            self.assertEqual(sampler.read(1.25), second)
            self.assertIsNone(sampler.read(1.45))
    def test_same_game_in_a_new_session_requires_fresh_motion(self):
        sampler = Sampler(CollectionProcess())
        sampler.reset(5)
        first, second = mvc2_frame(1), mvc2_frame(2)
        with patch("mvcfc_access.mvc2.read_collection_mvc2", side_effect=[first, second, second]):
            self.assertIsNone(sampler.read(1.00))
            self.assertEqual(sampler.read(1.05), second)
            sampler.reset(5)
            self.assertIsNone(sampler.read(1.10))

    def test_cps_direct_reader_validates_the_active_board_and_guest_byte_order(self):
        base = CollectionProcess.module_base
        ctx = 0x20000000
        cpu = 0x30000000
        board = cpu + 0x500800
        work = cpu + 0xFF0000
        selected = bytearray(0xD0)
        pack_into("<i", selected, 0, 0)
        pack_into("<Q", selected, 0xC8, cpu)
        memory = {
            (base + 0xACD3A0, 8): pack("<Q", ctx),
            (base + 0xCD6350, 16): pack("<QQ", board, cpu),
            (ctx + 8, 0xD0): bytes(selected),
            (ctx + 8, 4): bytes(selected[:4]),
            (ctx + 0xD0, 8): bytes(selected[0xC8:]),
            (board + 0x38, 8): pack("<Q", work),
        }
        # X-Men: Children of the Atom character selection, with swapped guest bytes.
        ram = bytearray(0x10000)
        for address, value in ((0x4880, 1), (0x4881, 1), (0x4885, 4), (0x4910, 6),
                               (0x4912, 1), (0x4900, 2), (0x4901, 1)):
            ram[address ^ 1] = value
        memory[work, len(ram)] = bytes(ram)
        read = lambda address, size: memory.get((address, size), b"")
        self.assertEqual(read_collection_cps(read, base, 0).label, ("Wolverine", ""))
        self.assertIsNone(read_collection_cps(read, base, 1))
        memory[board + 0x38, 8] = pack("<Q", work + 0x10000)
        self.assertIsNone(read_collection_cps(read, base, 0))


if __name__ == "__main__":
    unittest.main()
