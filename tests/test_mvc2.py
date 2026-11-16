from struct import pack_into
import unittest

from mvcfc_access import mvc2
from mvcfc_access.mvc2 import decode_mvc2, find_mvc2_actor_arrays, find_mvc2_ram, read_collection_mvc2


class Mvc2Tests(unittest.TestCase):
    def naomi_fixture(self):
        ram = bytearray(0x2FA000)
        pack_into("<8I", ram, 0x2A9CC, 0x0C0284CC, 0x0C2D6F84, 0x0C2D6F88,
                  0x0C1FBA00, 0x0C283E6C, 0x0C283FD5, 0x0C283FD6, 0x0C283FD7)
        pack_into("<8I", ram, 0x2DC04, 0x05A40524, 0x0C2D96A8, 0x0C2D96A9,
                  0x0C2FB158, 0x0C2D7088, 0x0C2FB15A, 0x0C02F894, 0x0C1C57B4)
        ram[0x2D6F88:0x2D6F8C] = bytes((2, 1, 2, 3))
        pack_into("<I", ram, 0x2D6F98, 320)
        ram[0x2F8378] = 94
        pack_into("<hhBB", ram, 0x2F838E, 72, 144, 2, 5)
        for i, char in enumerate((0, 6, 7, 9, 12, 13)):
            actor = 0x2D7088 + i * 0x5A4
            ram[actor + 2] = i % 2
            ram[actor + 0x52C] = char
            pack_into("<h", ram, actor + 0x420, 144)
            pack_into("<h", ram, actor + 0x424, 144)
        # Player one tagged in Wolverine. The visible point pair is slots 2 and 1.
        p1 = 0x2D7BD0
        p2 = 0x2D762C
        ram[p1] = ram[p2] = 1
        pack_into("<f", ram, p1 + 0x34, -45.5)
        pack_into("<f", ram, p2 + 0x34, 72.0)
        pack_into("<I", ram, p1 + 0x20C, 0x8C2D762C)
        pack_into("<I", ram, p2 + 0x20C, 0x0C2D7BD0)
        return ram

    def test_locates_relocated_naomi_ram_only_with_both_reference_pools(self):
        ram = self.naomi_fixture()
        self.assertEqual(find_mvc2_ram(bytes(0x120) + ram), [(0x120, "naomi-rev-a")])
        ram[0x2DC04] ^= 1
        self.assertEqual(find_mvc2_ram(ram), [])

    def test_distinguishes_the_dreamcast_reference(self):
        ram = bytearray(0x11000)
        ram[0x10030:0x10040] = b"Lib Handle Start"
        pack_into("<7I", ram, 0x10524, 0x8C26823C, 0x8C2152D0, 0x8C2152CC,
                  0x8C21528A, 0x8C21528C, 0x8C26A963, 0x8C174DFC)
        self.assertEqual(find_mvc2_ram(bytes(0x1000) + ram), [(0x1000, "dreamcast-ntsc-u")])
        self.assertIsNone(decode_mvc2(ram, "dreamcast-ntsc-u"))

    def test_returns_tagged_point_fighters_and_their_visible_health(self):
        ram = self.naomi_fixture()
        pack_into("<h", ram, 0x2D7BD0 + 0x420, 72)
        frame = decode_mvc2(ram, "naomi-rev-a")
        self.assertIsNotNone(frame)
        self.assertEqual(frame.label, ("Wolverine", "Cyclops"))
        self.assertEqual(frame.x, (-45.5, 72.0))
        self.assertEqual(frame.health, (50, 100))
        self.assertEqual(frame.phase, (2, 1, 2, 3))
        self.assertEqual(frame.freshness, 320)

    def test_ignores_stale_actors_outside_fight_and_unlinked_point_pairs(self):
        ram = self.naomi_fixture()
        ram[0x2D6F8A] = 1
        self.assertIsNone(decode_mvc2(ram, "naomi-rev-a"))
        ram[0x2D6F8A] = 2
        pack_into("<I", ram, 0x2D762C + 0x20C, 0)
        self.assertIsNone(decode_mvc2(ram, "naomi-rev-a"))

    def test_names_use_internal_ids_after_the_three_abyss_forms(self):
        ram = self.naomi_fixture()
        ram[0x2D7BD0 + 0x52C] = 0x2C
        ram[0x2D762C + 0x52C] = 0x39
        frame = decode_mvc2(ram, "naomi-rev-a")
        self.assertEqual(frame.label, ("Magneto", "Bone Claw Wolverine"))

    def test_uses_hud_timer_and_both_stock_and_partial_meter(self):
        ram = self.naomi_fixture()
        frame = decode_mvc2(ram, "naomi-rev-a")
        self.assertEqual(frame.timer, 94)
        self.assertEqual(frame.meter, (2.5, 5.0))
        ram[0x2F8378] = 255
        pack_into("<h", ram, 0x2F838E, -8)
        frame = decode_mvc2(ram, "naomi-rev-a")
        self.assertIsNone(frame.timer)
        self.assertEqual(frame.meter, (None, 5.0))

    def test_reports_relocated_actor_array_as_a_separate_research_candidate(self):
        ram = self.naomi_fixture()
        actor_data = ram[0x2D7088:0x2D9260]
        region = bytes(0x120) + actor_data + bytes(0x120)
        self.assertEqual(find_mvc2_actor_arrays(region), [(0x120, "sh4-actors")])
        self.assertEqual(find_mvc2_ram(region), [])
        self.assertIsNone(decode_mvc2(region, "sh4-actors"))


class CollectionFixture:
    image = 0x180000000
    work = 0x250000000

    def __init__(self):
        self.phase_check = bytearray.fromhex(
            "48 8b 05 79 41 8d 02 80 38 02 75 12 80 78 01 01 75 0c "
            "80 78 02 02 75 06 b8 01 00 00 00 c3 33 c0 c3"
        )
        self.roots = bytearray(0xD0)
        self.state = bytearray(0x33B18)
        self.assist_categories = bytearray()
        pack_into("<Q", self.roots, 0, self.work)
        pack_into("<Q", self.roots, 0x20, self.work + 0x3CB8)
        pack_into("<Q", self.roots, 0xC8, self.work + 0x324E0)
        self.state[0x3CB8:0x3CBC] = bytes((2, 1, 2, 3))
        pack_into("<I", self.state, 0x3CD4, 320)
        self.state[0x324E0] = 4
        self.state[0x32540] = 94
        pack_into("<hhBB", self.state, 0x32556, 72, 0, 2, 5)
        # P1 tagged to the third array slot. The fight HUD reads the point of
        # each reordered team, while inactive teammates stay in the actor array.
        self.p1 = 0x4C28
        self.p2 = 0x44F0
        pack_into("<Q", self.state, 0x32500, self.work + self.p1)
        pack_into("<Q", self.state, 0x32518, self.work + self.p2)
        for slot, side, character, x, health, enemy in (
            (self.p1, 0, 7, -45.5, 72, self.p2),
            (self.p2, 1, 6, 72.0, 144, self.p1),
        ):
            self.state[slot:slot + 3] = bytes((1, character, side))
            pack_into("<ff", self.state, slot + 0x50, x, 0.0)
            pack_into("<Q", self.state, slot + 0x2C0, self.work + enemy)
            pack_into("<h", self.state, slot + 0x578, health)

    def read(self, address, size):
        for base, data in (
            (self.image + 0x60B400, self.phase_check),
            (self.image + 0xAACBF0, self.assist_categories),
            (self.image + 0x2EDF560, self.roots),
            (self.work, self.state),
        ):
            offset = address - base
            if 0 <= offset and offset + size <= len(data):
                return bytes(data[offset:offset + size])
        return b""

    def frame(self):
        return read_collection_mvc2(self.read, self.image)

    def select(self, joined=1, pending=0):
        self.state[0x3CB8:0x3CBC] = bytes((2, 1, 1, 3))
        self.state[0x3D3C:0x3D3E] = bytes((joined, pending))
        self.state[0x33A38:0x33A3A] = bytes((1, 45))
        return self

    def selection(self):
        return mvc2.read_collection_mvc2_selection(self.read, self.image)

    def character_slot(self, side, slot):
        selector = 0x3DB8 + side * 0x738
        actor = selector + slot * 2 * 0x738
        self.state[selector + 4:selector + 7] = bytes((6, 1, 0))
        pack_into("<Q", self.state, selector + 0x28, self.work + actor)
        pack_into("<h", self.state, selector + 0x32, slot)
        self.state[0x33A0A + side] = ((1 << slot) - 1) * 0x11
        return actor

    def assist(self, side, slot, character, option):
        selector = 0x3DB8 + side * 0x738
        actor = selector + slot * 2 * 0x738
        self.state[0x33A08 + side] = 2
        self.state[0x33A0A + side] = 1 << slot
        self.state[0x33A38 + side] = 0
        self.state[selector + 4:selector + 7] = bytes((6, 2, 1))
        pack_into("<Q", self.state, selector + 0x28, self.work + actor)
        pack_into("<h", self.state, selector + 0x32, slot)
        self.state[actor + 0x655] = option
        self.state[actor + 0x6C0] = character
        return actor

    def speed(self, side, option):
        selector = 0x3DB8 + side * 0x738
        self.state[selector + 4:selector + 7] = bytes((7, 0, 2))
        self.state[0x33A08 + side] = 4
        self.state[0x33A0A + side] = 0x77
        self.state[0x33A38 + side] = 0
        self.state[0x3D41] = option


class CollectionMvc2Tests(unittest.TestCase):
    def test_reads_the_current_point_pair_and_hud_from_native_memory(self):
        fixture = CollectionFixture()
        frame = fixture.frame()
        self.assertIsNotNone(frame)
        self.assertEqual(frame.label, ("Wolverine", "Cyclops"))
        self.assertEqual(frame.x, (-45.5, 72.0))
        self.assertEqual(frame.health, (50, 100))
        self.assertEqual(frame.meter, (2.5, 5.0))
        self.assertEqual(frame.timer, 94)
        self.assertEqual(frame.freshness, 320)

    def test_ignores_native_actor_data_outside_the_supported_fight(self):
        for field, offset, value in (
            ("phase_check", 0, 0),
            ("roots", 0x21, 0),
            ("state", 0x3CB8, 1),
            ("state", 0x324E0, 2),
            ("state", 0x32500, 0),
        ):
            with self.subTest(offset=offset, field=field):
                fixture = CollectionFixture()
                getattr(fixture, field)[offset] = value
                self.assertIsNone(fixture.frame())

    def test_ignores_inconsistent_actor_data_and_snapshot_changes(self):
        fixture = CollectionFixture()
        pack_into("<Q", fixture.state, fixture.p1 + 0x2C0, 0)
        self.assertIsNone(fixture.frame())
        fixture = CollectionFixture()
        pack_into("<f", fixture.state, fixture.p1 + 0x50, float("nan"))
        self.assertIsNone(fixture.frame())

        fixture = CollectionFixture()

        def changing_reader(address, length):
            data = fixture.read(address, length)
            if address == fixture.work + 0x324E0:
                fixture.state[0x3CD4] += 1
            return data

        self.assertIsNone(read_collection_mvc2(changing_reader, fixture.image))

    def test_reads_the_visible_highlight_only_for_joined_players(self):
        fixture = CollectionFixture().select()
        self.assertIsNone(fixture.frame())
        selected = fixture.selection()
        self.assertEqual(selected.phase, "select")
        self.assertEqual(selected.label, ("Ryu", ""))
        pack_into("<I", fixture.state, 0x3CD4, 321)
        self.assertNotEqual(fixture.selection().signature, selected.signature)
        fixture.select(joined=1, pending=2)
        self.assertEqual(fixture.selection().label, ("Ryu", "Magneto"))
        fixture.state[0x33A38] = 0  # The roster highlight clears when a pick is confirmed.
        self.assertEqual(fixture.selection().label, ("", "Magneto"))

    def test_suppresses_missing_or_invalid_highlights_and_inactive_selection(self):
        self.assertIsNone(CollectionFixture().selection())
        for offset, value in ((0x33A38, 0), (0x33A38, 25), (0x33A38, 60),
                              (0x33A40, 1), (0x3CBB, 4), (0x3D3C, 4)):
            with self.subTest(offset=offset, value=value):
                fixture = CollectionFixture().select()
                fixture.state[offset] = value
                self.assertIsNone(fixture.selection())

    def test_reads_reselection_only_while_its_roster_is_running(self):
        fixture = CollectionFixture().select(joined=2)
        fixture.state[0x3CBA:0x3CBC] = bytes((2, 1))
        self.assertEqual(fixture.selection().label, ("", "Magneto"))
        for offset in (0x3D43, 0x3D52):
            fixture.state[offset] = 1  # Native dispatch skips the roster.
            self.assertIsNone(fixture.selection())
            fixture.state[offset] = 0

    def test_reads_assist_focus_for_the_current_team_slot(self):
        fixture = CollectionFixture().select(joined=3)
        fixture.character_slot(0, 1)
        actor = fixture.assist(1, 2, 0x2C, 0)
        selection = fixture.selection()
        self.assertEqual(selection.label, ("Ryu", "Magneto, assist type Alpha"))
        self.assertEqual(selection.selection_steps, ("Fighter 2 of 3", "Assist Type for Fighter 3"))
        self.assertEqual(selection.selection_title, "Character Select")
        fixture.state[actor + 0x655] = 1
        self.assertEqual(fixture.selection().label, ("Ryu", "Magneto, assist type Beta"))
        fixture.state[actor + 0x655] = 2
        self.assertEqual(fixture.selection().label, ("Ryu", "Magneto, assist type Gamma"))

    def test_reports_the_current_roster_step_after_selection_restarts(self):
        fixture = CollectionFixture().select()
        fixture.character_slot(0, 2)
        self.assertEqual(fixture.selection().selection_steps, ("Fighter 3 of 3", ""))
        fixture.state[0x33A40] = 1
        self.assertIsNone(fixture.selection())
        fixture.state[0x33A40] = 0
        fixture.character_slot(0, 0)
        self.assertEqual(fixture.selection().selection_steps, ("Fighter 1 of 3", ""))

    def test_reads_the_native_category_for_each_assist_option(self):
        fixture = CollectionFixture().select()
        fixture.assist_categories = bytearray((4, 0, 2))  # Ryu's renderer entries.
        actor = fixture.assist(0, 0, 0, 0)
        for option, label in enumerate(("Anti-air Type", "Projectile Type", "Expansion Type")):
            with self.subTest(option=option):
                fixture.state[actor + 0x655] = option
                self.assertTrue(fixture.selection().label[0].endswith(label))
        fixture.assist_categories[2] = 0xFF
        self.assertEqual(fixture.selection().label, ("Ryu, assist type Gamma", ""))

    def test_reads_only_the_active_speed_select_side(self):
        fixture = CollectionFixture().select()
        fixture.speed(0, 0)
        self.assertEqual(fixture.selection().selection_title, "Speed Select")
        self.assertEqual(fixture.selection().label, ("Normal", ""))
        fixture.speed(0, 1)
        self.assertEqual(fixture.selection().label, ("Turbo", ""))
        fixture.select(joined=3)
        fixture.speed(0, 1)
        self.assertEqual(fixture.selection().selection_title, "Character Select")
        self.assertEqual(fixture.selection().selection_steps[0], "Speed Select")
        self.assertEqual(fixture.selection().label, ("Turbo", "Magneto"))

    def test_ignores_unready_or_finished_speed_select(self):
        for offset, value in ((0x33A08, 3), (0x33A0A, 0x17), (0x3DBC, 8), (0x3DBE, 3), (0x3D41, 2)):
            with self.subTest(offset=offset, value=value):
                fixture = CollectionFixture().select()
                fixture.speed(0, 0)
                fixture.state[offset] = value
                self.assertIsNone(fixture.selection())

    def test_ignores_assist_state_during_animation_confirmation_and_stale_slots(self):
        for offset, value in ((0x33A08, 1), (0x33A0A, 0), (0x33A0A, 0x11), (0x3DBC, 4), (0x3DBE, 0),
                              (0x3DE0, 0), (0x3DEA, 3), (0x440D, 3), (0x4478, 0x18)):
            with self.subTest(offset=offset, value=value):
                fixture = CollectionFixture().select()
                fixture.assist(0, 0, 0, 0)
                fixture.state[offset] = value
                self.assertIsNone(fixture.selection())

    def test_rejects_a_torn_roster_snapshot(self):
        fixture = CollectionFixture().select()

        def changing_reader(address, length):
            data = fixture.read(address, length)
            if address == fixture.work + 0x33A08:
                fixture.state[0x33A38] += 1
            return data

        self.assertIsNone(mvc2.read_collection_mvc2_selection(changing_reader, fixture.image))


if __name__ == "__main__":
    unittest.main()
