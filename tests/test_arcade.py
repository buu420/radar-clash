import unittest

from mvcfc_access.arcade import decode_arcade, find_arcade_ram


def put(ram, offset, value, size=1):
    ram[offset:offset + size] = value.to_bytes(size, "big", signed=value < 0)


def word_swapped(ram):
    swapped = bytearray(len(ram))
    swapped[0::2] = ram[1::2]
    swapped[1::2] = ram[0::2]
    return bytes(swapped)


def fight(game):
    ram = bytearray(0x10000)
    data = (
        (0x4000, 0x4800, 4, 0x4880, 0x50, 0x190, 0x8F, None, None),
        (0x4000, 0x4800, 8, 0x4880, 0x50, 0x190, 0x90, 0x8FA2, None),
        (0x4000, 0x5000, 8, 0x5100, 0x52, 0x210, 0x90, 0xA014, None),
        (0x3800, 0x4800, 8, 0x4900, 0x52, 0x250, 0x90, None, 0x48C8),
        (0x3000, 0x4000, 8, 0x4100, 0x52, 0x270, 0x90, None, 0x40C8),
    )
    base, phase, fighting, state, char, life, full, anchor, on_point = data[game]
    put(ram, phase, fighting)
    put(ram, phase + 8, 0x78)
    put(ram, phase + 9, 28)
    put(ram, state, 1)
    put(ram, state + 1, 1)
    put(ram, state + 4, 8, 2)
    if anchor:
        put(ram, anchor, 0xFF0000 + base, 4)
    for side in range(2):
        player = base + side * 0x400
        put(ram, player, 1)
        put(ram, player + 1, 1)
        put(ram, player + 3, int(side == 0))
        put(ram, player + char, 2 + side * 2, 2)
        put(ram, player + life, full if side == 0 else 72, 2)
        put(ram, player + 0x0C, -20 if side == 0 else 300, 2)
        put(ram, player + 0x10, 472, 2)
        if on_point:
            put(ram, on_point + 8 * side, 0xFF0000 + player, 4)
            put(ram, on_point + 8 * side + 4, 0xFF0800 + player, 4)
    return ram


def punisher():
    ram = bytearray(0x10000)
    put(ram, 0x5ACE, 8, 2)
    put(ram, 0x5B3E, 1)
    put(ram, 0x5B40, 1)
    put(ram, 0x5BB9, 2)
    put(ram, 0x5FA0, 1)
    put(ram, 0x18AA, 0xBF, 2)
    put(ram, 0x18AC, 16, 2)
    put(ram, 0x18AE, 4, 2)
    put(ram, 0x735E, 4, 2)
    put(ram, 0x8E68, 1)
    put(ram, 0x8E88, 120, 2)
    put(ram, 0x8E9E, 68, 2)
    return ram


class ArcadeTests(unittest.TestCase):
    def test_each_cps2_fight_uses_its_own_health_layout(self):
        names = [("Psylocke", "Colossus"), ("Captain America", "Hulk"), ("Cyclops", "Storm"),
                 ("Cyclops", "Captain America"), ("War Machine", "Captain America")]
        for game in range(5):
            with self.subTest(game=game):
                frame = decode_arcade(bytes(fight(game)), game, "be")
                self.assertIsNotNone(frame)
                self.assertEqual(frame.phase, "fight")
                self.assertEqual(frame.x, (-20.0, 300.0))
                self.assertEqual(frame.health, (100, 50))
                self.assertEqual(frame.label, names[game])
                self.assertEqual(frame.timer, 78)
                self.assertEqual(frame.meter_label, ("X-Power", "Infinity Gauge", "Hyper Combo Gauge",
                                                     "Hyper Combo Gauge", "Hyper Combo Gauge")[game])

    def test_locator_resolves_unaligned_base_and_word_swapped_fight(self):
        region = b"junk!" + word_swapped(fight(2)) + bytes(250)
        self.assertEqual(find_arcade_ram(region, 2), [(5, "swap16")])
        frame = decode_arcade(region[5:5 + 0x10000], 2, "swap16")
        self.assertEqual((frame.x, frame.timer), ((-20.0, 300.0), 78))
        self.assertIsNone(decode_arcade(region[5:5 + 0x10000], 2, "be"))

    def test_ignores_an_attract_round_and_a_decided_round(self):
        demo = fight(0)
        demo[0x4880] = 0
        self.assertIsNone(decode_arcade(bytes(demo), 0, "be"))
        ended = fight(0)
        ended[0x4800] = 6
        self.assertIsNone(decode_arcade(bytes(ended), 0, "be"))
        self.assertEqual(find_arcade_ram(bytes(demo + ended), 0), [])

    def test_tag_uses_the_on_point_record_and_shared_gauge(self):
        ram = fight(4)
        put(ram, 0x40C8, 0xFF3800, 4)
        put(ram, 0x40CC, 0xFF3000, 4)
        put(ram, 0x380C, 330, 2)
        put(ram, 0x3810, 472, 2)
        put(ram, 0x3852, 0x12, 2)
        put(ram, 0x3A70, 108, 2)
        put(ram, 0x3A72, 72, 2)
        put(ram, 0x3A74, 2)
        frame = decode_arcade(bytes(ram), 4, "be")
        self.assertEqual(frame.x, (330.0, 300.0))
        self.assertEqual(frame.label, ("Ryu", "Captain America"))
        self.assertEqual(frame.health, (75, 50))
        self.assertEqual(frame.meter, (2.5, 0.0))

    def test_timer_subcounter_changes_freshness_before_the_display_changes(self):
        ram = fight(0)
        before = decode_arcade(bytes(ram), 0, "be")
        ram[0x4809] -= 1
        after = decode_arcade(bytes(ram), 0, "be")
        self.assertEqual(before.timer, after.timer)
        self.assertNotEqual(before.signature, after.signature)

    def test_idle_training_animation_can_keep_frozen_timer_fresh(self):
        ram = fight(1)
        before = decode_arcade(bytes(ram), 1, "be")
        put(ram, 0x4034, 0x0012CA14, 4)
        after = decode_arcade(bytes(ram), 1, "be")
        self.assertEqual((before.timer, before.x, before.health), (after.timer, after.x, after.health))
        self.assertNotEqual(before.signature, after.signature)

    def test_selection_reports_the_cursor_without_combat_values(self):
        ram = bytearray(0x10000)
        put(ram, 0x4880, 1)
        put(ram, 0x4881, 1)
        put(ram, 0x4884, 4, 2)
        put(ram, 0x4904, 2, 2)
        put(ram, 0x491E, 19)
        put(ram, 0x491F, 22)
        put(ram, 0x492C, 6, 2)
        self.assertEqual(find_arcade_ram(bytes(ram), 1), [(0, "be")])
        frame = decode_arcade(bytes(ram), 1, "be")
        self.assertEqual(frame.phase, "select")
        self.assertEqual(frame.label, ("Iron Man", ""))
        self.assertEqual(frame.timer, 19)
        ram[0x491F] -= 1
        self.assertNotEqual(frame.signature, decode_arcade(bytes(ram), 1, "be").signature)
        frame = decode_arcade(bytes(ram), 1, "be")
        put(ram, 0x492C, 8, 2)
        after = decode_arcade(bytes(ram), 1, "be")
        self.assertEqual(after.label, ("Wolverine", ""))
        self.assertNotEqual(frame.signature, after.signature)
        self.assertEqual(frame.health, (None, None))
        self.assertIsNone(frame.x)
        put(ram, 0x4910, 1)  # The side is done and its roster cursor is no longer active.
        self.assertIsNone(decode_arcade(bytes(ram), 1, "be"))

    def test_punisher_stage_has_visible_health_and_clock_without_a_fake_enemy(self):
        ram = punisher()
        put(ram, 0xA928, 1)
        put(ram, 0xA948, 156, 2)
        put(ram, 0xA95E, 88, 2)
        self.assertEqual(find_arcade_ram(b"pad" + word_swapped(ram), 6), [(3, "swap16")])
        frame = decode_arcade(bytes(ram), 6, "be")
        self.assertEqual((frame.phase, frame.timer), ("stage", 28))
        self.assertEqual(frame.label, ("Punisher", ""))
        self.assertEqual(frame.health, (50, None))
        self.assertIsNone(frame.x)
        self.assertFalse(frame.enemy_target)

    def test_punisher_go_uses_the_drawn_arrow_and_tracks_the_blink_sequence(self):
        ram = punisher()
        slot = 0xFBA8
        put(ram, slot, 1)
        put(ram, slot + 0x72, 0x08EB26, 4)
        put(ram, 0x6011, 4)
        for state, blink, cycles, prompt, visible in (
            (0, 0, 0, "", False),      # Armed and watching.
            (4, 0, 0, "", False),      # First draw is still pending.
            (4, 8, 2, "Go right.", True),
            (4, 12, 2, "Go right.", True),
            (4, 16, 2, "Go right.", False),
            (4, 4, 1, "Go right.", False),  # Frame between blank and the next flash.
            (8, 8, 2, "Go left.", True),
            (0, 0, 0, "", False),
        ):
            with self.subTest(state=state, blink=blink):
                put(ram, slot + 8, state, 2)
                put(ram, slot + 10, blink, 2)
                put(ram, slot + 0xBC, cycles, 2)
                frame = decode_arcade(word_swapped(ram), 6, "swap16")
                self.assertEqual((frame.movement_prompt, frame.movement_visible), (prompt, visible))

    def test_punisher_go_keeps_a_still_scene_fresh_and_survives_an_area_transition(self):
        ram = punisher()
        slot = 0xF068
        put(ram, slot, 1)
        put(ram, slot + 0x72, 0x08EB26, 4)
        put(ram, slot + 8, 4, 2)
        put(ram, slot + 10, 8, 2)
        put(ram, 0x6011, 0x80)  # The sign remains drawn until the watcher blanks it.
        put(ram, slot + 0xBE, 19, 2)
        before = decode_arcade(bytes(ram), 6, "be")
        put(ram, slot + 0xBE, 18, 2)
        self.assertNotEqual(decode_arcade(bytes(ram), 6, "be").signature, before.signature)
        self.assertEqual(before.movement_prompt, "Go right.")
        put(ram, slot, 0)
        self.assertEqual(decode_arcade(bytes(ram), 6, "be").movement_prompt, "")
        put(ram, slot, 1)
        put(ram, 0x5ACE, 0x0C, 2)
        put(ram, 0x735E, 0, 2)
        transition = decode_arcade(bytes(ram), 6, "be")
        self.assertIsNotNone(transition)
        self.assertEqual((transition.phase, transition.timer, transition.health, transition.movement_prompt),
                         ("navigation", None, (None, None), "Go right."))

        put(ram, 0x5FA0, 0)
        self.assertIsNone(decode_arcade(bytes(ram), 6, "be"))
        put(ram, 0x5FA0, 1)
        put(ram, 0x5ACE, 0x10, 2)
        self.assertIsNone(decode_arcade(bytes(ram), 6, "be"))

    def test_xmcota_cursor_uses_the_game_screen_order(self):
        ram = bytearray(0x10000)
        ram[0x4880:0x4882] = b"\x01\x01"
        put(ram, 0x4884, 4, 2)
        put(ram, 0x4901, 1)
        put(ram, 0x4910, 1016, 2)
        put(ram, 0x4912, 1)
        frame = decode_arcade(bytes(ram), 0, "be")
        self.assertEqual(frame.label, ("Storm", ""))
        put(ram, 0x4910, 1015, 2)
        self.assertNotEqual(frame.signature, decode_arcade(bytes(ram), 0, "be").signature)
        put(ram, 0x4912, 0x3A)
        self.assertEqual(find_arcade_ram(bytes(ram), 0), [])

    def test_tag_roster_reads_second_pick_and_excludes_the_mode_menu(self):
        ram = bytearray(0x10000)
        ram[0x4100:0x4102] = b"\x01\x01"
        put(ram, 0x4104, 4, 2)
        put(ram, 0x416E, 12)
        put(ram, 0x416F, 33)
        put(ram, 0x4180, 3)
        put(ram, 0x4183, 1)
        put(ram, 0x4184, 4, 2)
        put(ram, 0x418C, 0x12, 2)
        frame = decode_arcade(bytes(ram), 4, "be")
        self.assertEqual((frame.label, frame.timer), (("Ryu", ""), 12))
        put(ram, 0x4183, 2)
        put(ram, 0x4184, 8, 2)
        self.assertIsNone(decode_arcade(bytes(ram), 4, "be"))

    def test_xmcota_mode_select_does_not_report_a_confirmed_or_cpu_side(self):
        ram = bytearray(0x10000)
        ram[0x4880:0x4882] = b"\x01\x03"
        put(ram, 0x4884, 4, 2)
        put(ram, 0x4904, 4, 2)
        put(ram, 0x4906, 4, 2)
        put(ram, 0x4910, 0x2F0, 2)
        put(ram, 0x4003, 1)
        put(ram, 0x4918, 1)
        frame = decode_arcade(bytes(ram), 0, "be")
        self.assertEqual((frame.selection_title, frame.label), ("Mode Select", ("Automatic", "")))
        put(ram, 0x4919, 1)
        self.assertIsNone(decode_arcade(bytes(ram), 0, "be"))

    def test_control_and_speed_pickers_read_their_own_live_step(self):
        choices = (
            (1, 0x4880, 0x4920, 4, 2, 4, "Mode Select", "Auto"),
            (2, 0x5100, 0x5180, 8, 5, 2, "Mode Select", "Turbo"),
            (3, 0x4900, 0x4980, 8, 5, 2, "Mode Select", "Easy"),
            (3, 0x4900, 0x4980, 14, 8, 2, "Speed Select", "Turbo"),
            (4, 0x4100, 0x4180, 10, 6, 0, "Mode Select", "Manual"),
            (4, 0x4100, 0x4180, 16, 9, 0, "Speed Select", "Normal"),
        )
        for game, state, record, step, drawn, cursor, heading, value in choices:
            with self.subTest(game=game, step=step):
                ram = bytearray(0x10000)
                ram[state:state + 2] = b"\x01\x01"
                put(ram, state + 4, 4, 2)
                if game == 1:
                    put(ram, 0x4904, 2, 2)
                put(ram, record, drawn)
                put(ram, record + 4, step, 2)
                put(ram, record + 0x0E, cursor, 2)
                frame = decode_arcade(bytes(ram), game, "be")
                self.assertEqual((frame.label[0], frame.selection_steps[0]), (value, heading))
                put(ram, record, 0)
                self.assertIsNone(decode_arcade(bytes(ram), game, "be"))

    def test_partner_roulette_speaks_the_result_once_the_renderer_locks_it(self):
        ram = bytearray(0x10000)
        ram[0x4100:0x4102] = b"\x01\x01"
        put(ram, 0x4104, 4, 2)
        node = 0x46BA
        put(ram, 0xDA44, 0xFF0000 + node, 4)
        put(ram, 0xDA4C, 1, 2)
        put(ram, node + 0x24, 0x58, 2)
        put(ram, node + 0x26, 6)
        put(ram, node + 0x54, 0xFF4140, 4)
        put(ram, 0x40D8, 0x4C, 2)
        put(ram, node + 4, 8, 2)
        frame = decode_arcade(bytes(ram), 4, "be")
        self.assertEqual((frame.selection_title, frame.label), ("Special Partner", ("Roulette", "")))
        put(ram, node + 4, 10, 2)
        self.assertEqual(decode_arcade(bytes(ram), 4, "be").label, ("Jubilee", ""))
        put(ram, node + 0x63, 1)
        self.assertIsNone(decode_arcade(bytes(ram), 4, "be"))

    def test_x_power_uses_the_visible_level_byte(self):
        ram = fight(0)
        put(ram, 0x4198, 1)
        put(ram, 0x4598, 2)
        self.assertEqual(decode_arcade(bytes(ram), 0, "be").meter, (2.0, 3.0))

    def test_punisher_uses_the_rendered_enemy_name_and_bar(self):
        ram = punisher()
        # An active Chrys actor and its on-screen HUD entry after a hit.
        put(ram, 0x1806, 0x59, 2)
        put(ram, 0x1808, 0x10, 2)
        put(ram, 0x180A, 68, 2)
        put(ram, 0x180C, 104, 2)
        put(ram, 0x1846, 8, 2)
        put(ram, 0x1848, 8, 2)
        put(ram, 0x184E, 0x59, 2)
        put(ram, 0xAE68, 1)
        put(ram, 0xAE88, 156, 2)
        put(ram, 0xAE9E, 65, 2)
        put(ram, 0xAEC4, 0x59, 2)
        frame = decode_arcade(bytes(ram), 6, "be")
        self.assertEqual(frame.label, ("Punisher", "Chrys"))
        self.assertEqual(frame.health, (50, 50))
        self.assertEqual(frame.x, (120.0, 156.0))
        self.assertTrue(frame.enemy_target)

        put(ram, 0xAE88, 475, 2)
        frame = decode_arcade(bytes(ram), 6, "be")
        self.assertEqual(frame.label[1], "Chrys")
        self.assertIsNone(frame.x)

        put(ram, 0x1846, 0, 2)
        frame = decode_arcade(bytes(ram), 6, "be")
        self.assertFalse(frame.enemy_target)
        self.assertEqual(frame.health, (50, None))

    def test_punisher_declines_to_locate_two_matching_enemies_without_target_pointer(self):
        ram = punisher()
        put(ram, 0x1806, 0x59, 2)
        put(ram, 0x1808, 0x10, 2)
        put(ram, 0x180A, 68, 2)
        put(ram, 0x1846, 8, 2)
        put(ram, 0x1848, 8, 2)
        put(ram, 0x184E, 0x59, 2)
        for enemy, x in ((0xAE68, 156), (0xAF28, 55)):
            put(ram, enemy, 1)
            put(ram, enemy + 0x20, x, 2)
            put(ram, enemy + 0x36, 68, 2)
            put(ram, enemy + 0x5C, 0x59, 2)
        self.assertIsNone(decode_arcade(bytes(ram), 6, "be").x)
        put(ram, 0x8EC6, 0xAF28, 2)
        self.assertEqual(decode_arcade(bytes(ram), 6, "be").x, (120.0, 55.0))

    def test_rejects_truncated_unknown_and_invalid_clock_samples(self):
        ram = fight(1)
        self.assertEqual(find_arcade_ram(bytes(ram[:0xFFFF]), 1), [])
        self.assertIsNone(decode_arcade(bytes(ram[:0xFFFF]), 1, "be"))
        self.assertIsNone(decode_arcade(bytes(ram), 5, "be"))
        self.assertIsNone(decode_arcade(bytes(ram), 1, "host"))
        ram[0x4808] = 0x6D
        self.assertIsNone(decode_arcade(bytes(ram), 1, "be"))


if __name__ == "__main__":
    unittest.main()
