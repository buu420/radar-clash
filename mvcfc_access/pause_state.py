"""Read the active child of the collection's pause menu."""
from __future__ import annotations

import re
from struct import unpack_from

from mvcfc_access.option_state import OptionView, _i32, _row, clean


MARQUEE = 0x8E75C0
MOVES = 0x8E5380
DISPLAY = 0x8E9DB0
GAME_SETTINGS = 0x8E9FC8
KEYBOARD = 0x8EA1F0
CONTROLLER = 0x8EA638
TRAINING = 0x8EB0B8
VERSUS = 0x8EE2D8

PAUSE_SIZES = {
    MARQUEE: 0x390, MOVES: 0x530, DISPLAY: 0x420, KEYBOARD: 0x610, CONTROLLER: 0x1E00,
    TRAINING: 0x7F0, VERSUS: 0x3C0, GAME_SETTINGS: 0x660,
}
_PAUSE_CHILDREN = {
    8: (MARQUEE,), 9: (MOVES,), 10: (KEYBOARD, CONTROLLER), 11: (DISPLAY,), 12: (TRAINING,), 13: (VERSUS,),
}
_KEY_NAMES = {
    "RETURN": "Enter", "ESCAPE": "Escape", "BACK": "Backspace", "LMENU": "Left Alt", "RMENU": "Right Alt",
    "LCONTROL": "Left Ctrl", "RCONTROL": "Right Ctrl", "LSHIFT": "Left Shift", "RSHIFT": "Right Shift",
    "PRIOR": "Page Up", "NEXT": "Page Down", "UP": "Up Arrow", "DOWN": "Down Arrow",
    "LEFT": "Left Arrow", "RIGHT": "Right Arrow",
}
_PAD_NAMES = (
    "Control Type", "X", "A", "Y", "B", "Right bumper", "Right trigger", "Left bumper", "Left trigger",
    "Select", "Start", "Right stick click", "Left stick click", "Default",
)
_MOVE_GLYPHS = (
    "", "P", "LP", "MP", "HP", "K", "LK", "MK", "HK", "8", "2", "4", "6", "7", "9", "2T", "4T", "6T",
    "641236", "1T", "319", "41236", "63214", "6248", "214", "236", "623", "421", "632", "412", "12369",
    "46", "1", "3", "23", "2369", "41", "263", "28", "64", "", "896", "A", "B", "K2", "", "", "",
    "1632143", "", "START", "2363214", "P3", "K3", "", "2141236", "123", "AT", "AC", "", "5",
)
_DIRECTIONS = (
    "", "down back", "down", "down forward", "back", "neutral", "forward", "up back", "up", "up forward",
)
_MOVE_BUTTONS = {
    "P": "punch", "LP": "light punch", "MP": "medium punch", "HP": "heavy punch",
    "K": "kick", "LK": "light kick", "MK": "medium kick", "HK": "heavy kick",
    "K2": "two kicks together", "P3": "three punches together", "K3": "three kicks together", "START": "Start",
    "AT": "assist 1", "AC": "assist 2",
}
_MOVE_NAMES = (
    (0xA4E770, 13), (0xA4E840, 13), (0xA4E910, 19), (0xA4EA40, 26),
    (0xA4EBE0, 23), (0xA4ED50, 59), (0xA4F100, 2),
)
_MOVE_ICON = re.compile(r"<ICON C_([A-Z0-9]+)>")


def _move_glyph(glyph: str, game: int) -> str:
    # The game's arrows use numpad directions for a right-facing character.
    if len(glyph) == 2 and glyph[0] in "123456789" and glyph[1] == "T":
        return "hold " + _DIRECTIONS[int(glyph[0])]
    if glyph.isdecimal():
        return ", ".join(_DIRECTIONS[int(direction)] for direction in glyph)
    if glyph in ("A", "B"):
        return ("attack" if glyph == "A" else "jump") if game == 6 else glyph
    return _MOVE_BUTTONS.get(glyph, "")


class PausePanels:
    def __init__(self, process, catalog, text, child, table_value, games):
        self.process = process
        self.catalog = catalog
        self.text = text
        self.child = child
        self.table_value = table_value
        self.games = games

    def _rows(self, title, cursor, names, help_text="", hints=""):
        if 0 <= cursor < len(names) and names[cursor]:
            return OptionView(self.text(title), names[cursor], tuple(names), help_text, hints)
        return None

    def _display(self, data):
        cursor, count = unpack_from("<2i", data, 0x330)
        if not 0 <= cursor < count <= 8:
            return None
        names = []
        for i in range(count):
            offset = i * 4
            label = _i32(data, 0x358 + offset)
            value = _i32(data, 0x398 + offset)
            limit = _i32(data, 0x3B8 + offset)
            if not 0 <= value < limit <= 11:
                spoken = ""
            elif label in (517, 522):
                if value == 0:
                    spoken = self.text(518 if label == 517 else 523)
                else:
                    variant = self._image_string(0xA5A288, value) or str(value)
                    spoken = f"{self.text(524).replace('%d', '').strip()} {variant}"
            elif label in (534, 535):
                spoken = f"{value} of {limit - 1}"
            elif label == 2675:
                spoken = self.text(528) if value == 0 else f"{value + 1} times"
            else:
                value_ids = {525: (526, 527, 528, 529, 530), 531: (532, 533)}
                ids = value_ids.get(label, ())
                spoken = self.text(ids[value]) if value < len(ids) else ""
            names.append(_row(self.text(label), spoken))
        return self._rows(516, cursor, names, self.text(_i32(data, 0x378 + cursor * 4)))

    def game_settings(self, data):
        game = _i32(data, 0x330)
        tab, tabs, _, cursor, count = unpack_from("<5i", data, 0x350)
        if data[8] not in (1, 2) or game not in range(len(self.games)) or not 1 <= count <= 20:
            return None
        names = []
        for i in range(count):
            item = _i32(data, 0x364 + i * 4)
            if item not in range(20):
                return None
            offset = item * 4
            message = _i32(data, 0x564 + offset)
            name = self.text(message) if message > 0 else ""
            value = _i32(data, 0x384 + offset)
            limit = _i32(data, 0x474 + offset)
            kind = _i32(data, 0x514 + offset)
            shown = ""
            if 0 <= value < limit <= 40:
                if item == 16 and value in range(len(self.games)):
                    shown = self.games[value]
                elif item == 17 and value in range(2):
                    shown = self.text(53 + value)
                elif kind == 0:
                    message = _i32(data, 0x5B4 + offset)
                    if message:
                        shown = self.text(message + value)
                    elif value < 3:
                        shown = self._image_string(0xA5A328, value)
                elif kind > 0:
                    shown = str(value + int(limit == 8))
            names.append(_row(name, shown) if name else "")
        title = _row(self.text(221), self.games[game])
        if data[8] == 2:
            focus = f"Page {tab + 1} of {tabs}" if 1 < tabs <= 8 and 0 <= tab < tabs else ""
            return OptionView(title, focus, tuple(names))
        if cursor not in range(count) or not names[cursor]:
            return None
        item = _i32(data, 0x364 + cursor * 4)
        return OptionView(title, names[cursor], tuple(names), self.text(_i32(data, 0x604 + item * 4)))

    def controls(self, parent):
        for kind, decode in ((KEYBOARD, self._keyboard), (CONTROLLER, self._controller)):
            data = self.child(parent, kind)
            if data and data[8] == 1:
                return decode(data)
        return None

    def _training(self, data):
        tab, tabs = unpack_from("<2i", data, 0x338)
        if not 0 <= tab < tabs <= 4:
            return None
        cursor, count = _i32(data, 0x350 + tab * 4), _i32(data, 0x360 + tab * 4)
        category = _i32(data, 0x340 + tab * 4)
        headings = (562, 600, 601, 612)
        if not 0 <= cursor < count <= 8 or category not in range(len(headings)):
            return None
        names = []
        for i in range(count):
            entry = tab * 0x20 + i * 4
            name = self.text(_i32(data, 0x5F0 + entry))
            value = _i32(data, 0x3F0 + entry)
            kind = _i32(data, 0x770 + entry)
            limit = _i32(data, 0x470 + entry)
            if 0 <= value < limit <= 32:
                if kind == 0:
                    name = _row(name, self.text(_i32(data, 0x670 + entry) + value))
                elif kind == 2:
                    name = _row(name, f"{value + 1} of {limit}")
                elif kind == 3:
                    name = _row(name, f"{value} of {limit - 1}")
            names.append(name)
        help_text = self.text(_i32(data, 0x6F0 + tab * 0x20 + cursor * 4))
        return self._rows(headings[category], cursor, names, help_text)

    def _versus(self, data):
        cursor, count = unpack_from("<2i", data, 0x338)
        if not 0 <= cursor < count <= 4:
            return None
        names = []
        labels = (2673, 112, 86, 164)
        for i in range(count):
            item = _i32(data, 0x340 + 4 * i)
            if item not in range(len(labels)):
                return None
            value, limit = _i32(data, 0x380 + 4 * item), _i32(data, 0x3A0 + 4 * item)
            text = ""
            if item < 3 and 0 <= value < limit <= 32:
                base = self.table_value(0xA5B308, item, 3)
                text = self.text(base + value) if base else ""
            names.append(_row(self.text(labels[item]), text))
        return self._rows(2671, cursor, names)

    def _key(self, message):
        if message < 0:
            return ""
        try:
            raw = self.catalog[message]
        except (IndexError, KeyError):
            return ""
        match = re.search(r"<ICON KB_([A-Z0-9_]+)>", raw)
        if not match:
            return self.text(message)
        key = match[1]
        return _KEY_NAMES.get(key, key.replace("_", " ").title() if len(key) > 1 else key)

    def _keyboard(self, data):
        game, cursor, count = unpack_from("<3i", data, 0x330)
        preset, used = _i32(data, 0x380), _i32(data, 0x37C)
        if not (game in range(7) and count == 16 and 0 <= cursor < count and 0 <= used <= 14
                and preset in range(4)):
            return None
        names = [""] * 16
        names[0] = _row(self.text(227), self.text(229 + preset))
        names[-1] = self.text(164)
        game_table = self._image_pointer(0xA5A430, game)
        for i in range(1, used + 1):
            action = _i32(data, 0x338 + i * 4)
            if action in range(7):
                label = self.table_value(0xA5A410, action, 7)
            elif 7 <= action < 32 and game_table:
                label = self.table_value(game_table, action - 7, 25)
            else:
                continue
            key = _i32(data, 0x380 + preset * 0x40 + 4 * i)
            msg = self.table_value(0xA5A470, key, 0x44)
            names[i] = _row(self.text(label) if label else "", self._key(msg) if msg else "")
        return self._rows(418, cursor, names)

    def _controller(self, data):
        start, row, count = unpack_from("<3i", data, 0x338)
        player, players = unpack_from("<2i", data, 0x1DE8)
        game = _i32(data, 0x330)
        if not (0 <= start <= start + row < count == len(_PAD_NAMES) and 0 <= row < 8
                and 0 <= player < 4 and 1 <= players <= 4 and game in range(7)):
            return None
        preset = _i32(data, 0x344 + player * 4)
        if preset not in range(4):
            return None
        visible = (0, *range(start + 1, min(start + 7, count - 1)), count - 1)
        cursor = count - 1 if row == 7 else (0 if row == 0 else start + row)
        if cursor not in visible:
            return None
        names = []
        for index in visible:
            name = _PAD_NAMES[index]
            if index == 0:
                name = _row(name, self.text(229 + preset))
            elif index < count - 1:
                name = _row(name, self._controller_action(data, game, player, preset, index))
            names.append(name)
        player_name = self.text(152 + player) if players > 1 else ""
        view = self._rows(222, visible.index(cursor), names)
        return OptionView(_row(view.title, player_name), view.focus, view.visible) if view else None

    def _controller_action(self, data, game, player, preset, index):
        base = self.process.module_base
        context_ptr = self.process.read(base + 0xACD3A8, 8)
        if len(context_ptr) == 8:
            context = unpack_from("<Q", context_ptr)[0]
            system_ptr = self.process.read(context + 0xD04B8, 8)
            if len(system_ptr) == 8:
                system = self.process.read(unpack_from("<Q", system_ptr)[0] + 0x14, 12)
                if len(system) == 12:
                    for setting, button in zip((515, 233, 514), unpack_from("<3i", system)):
                        if button in range(8) and index == self.table_value(0xA5A670, button, 8):
                            return self.text(setting)
        binding = _i32(data, 0x364 + (player * 4 + preset) * 0x80 + index * 4) & 0xFFFF
        kind = self.process.read(base + 0xA4E06B + game * 0x50, 1)
        if binding >= 0x100 or not kind or kind[0] >= 16:
            return ""
        message = self.table_value(0xA35450 + kind[0] * 0x2C2C + binding * 0x14, 0, 1)
        return self.text(message) if message else ""

    def _image_pointer(self, table, index):
        base = self.process.module_base
        data = self.process.read(base + table + index * 8, 8)
        pointer = unpack_from("<Q", data)[0] - base if len(data) == 8 else 0
        return pointer if 0x8D0000 <= pointer < 0xAC0000 else 0

    def _image_string(self, table, index):
        pointer = self._image_pointer(table, index)
        if not pointer:
            return ""
        data, end, _ = self.process.read(self.process.module_base + pointer, 32).partition(b"\0")
        return data.decode("ascii", "ignore") if end and data.isascii() else ""

    def _moves(self, data):
        game, start, count = _i32(data, 0x330), _i32(data, 0x414), _i32(data, 0x418)
        tab, tabs = unpack_from("<2i", data, 0x348)
        if not (game in range(7) and 0 <= tab < tabs <= 2 and 0 <= start < count <= 48):
            return None
        table = self._image_pointer(0xA58D38, game)
        if not table:
            return None
        stop = min(start + 10, count)
        rows = []
        for i in range(start, stop):
            entry = _i32(data, 0x354 + i * 4)
            if 0 <= entry < 4096:
                record = self.process.read(self.process.module_base + table + entry * 12, 12)
                if len(record) != 12:
                    continue
                name = self.text(_i32(record, 4))
                if name and game in (3, 4, 5) and record[1] & 0x10:
                    name = _row(name, "Level 3")
                command, before, after = unpack_from("<HBB", record, 8)
                parts = (
                    name,
                    self._move_note(0xA58AD0, before, 96, game),
                    self._command(command, game),
                    self._move_note(0xA58C50, after, 58, game),
                    self._move_shortcut(record[2], game),
                )
                row = ". ".join(part for part in parts if part)
                if row:
                    rows.append(row)
        kind = self.text(840 if tab else 839)
        fighter = self._move_fighter(data, game) if tab == 0 else ""
        title = _row(self.text(248), fighter or kind)
        position = f"{start + 1} to {stop} of {count}"
        return OptionView(title, rows[0] if rows else position, tuple(rows), help=position)

    def _move_fighter(self, data, game):
        variant, cursor, count = _i32(data, 0x334), _i32(data, 0x340), _i32(data, 0x344)
        if variant not in (0, 1) or not 0 <= cursor < count <= 64:
            return ""
        roster = unpack_from("<Q", data, 0x338)[0]
        base = self.process.module_base
        if not base + 0x8D0000 <= roster < base + 0xAC0000:
            return ""
        chosen = self.process.read(roster + cursor, 1)
        table, limit = _MOVE_NAMES[game]
        if not chosen or chosen[0] >= limit:
            return ""
        return self._image_string(table, chosen[0] if game == 6 else chosen[0] * 2 + variant)

    def _command(self, index, game):
        # The text-token table is indexed starting at glyph 61, at the end of this pointer table.
        if not 0 <= index < (0xA58A88 - 0xA578F0) // 8:
            return ""
        pointer = self._image_pointer(0xA578F0, index)
        if not pointer:
            return ""
        command, sep, _ = self.process.read(self.process.module_base + pointer, 48).partition(b"\0")
        if not sep:
            return ""
        result = []
        previous_button = False
        for token in command:
            if token >= len(_MOVE_GLYPHS):
                message = self.table_value(0xA58994, token, 0x100)
                text = self.text(message) if message else ""
                text = {"+": "plus", "/": "or", "→": "then"}.get(text, text)
                button = False
            else:
                glyph = _MOVE_GLYPHS[token]
                text = _move_glyph(glyph, game)
                button = glyph in _MOVE_BUTTONS or glyph in ("A", "B")
            if not text:
                return ""
            if button and previous_button:
                result[-1] += f" plus {text}"
            else:
                result.append(text)
            previous_button = button
        return ", ".join(result)

    def _move_note(self, table, index, count, game):
        message = self.table_value(table, index, count) if index else 0
        if message <= 0:
            return ""
        try:
            raw = self.catalog[message]
        except (IndexError, KeyError):
            return ""

        def icons(match):
            glyphs = _MOVE_ICON.findall(match[0])
            joiner = " plus " if all(glyph in _MOVE_BUTTONS for glyph in glyphs) else ", "
            return f" {joiner.join(_move_glyph(glyph, game) or glyph for glyph in glyphs)} "

        raw = re.sub(r"</?SIZE[^>]*>", "", raw)
        raw = re.sub(r"(?:<ICON C_[A-Z0-9]+>)+", icons, raw)
        return clean(raw.replace("+", " plus ").replace("/", " or "))

    def _move_shortcut(self, value, game):
        button, direction = divmod(value, 16)
        if button not in (1, 2) or direction not in range(len(_DIRECTIONS)):
            return ""
        message = 1137 if button == 1 else 1138 + min(game, 2)
        name = self.text(message)
        if not name:
            return ""
        prefix = f"{_DIRECTIONS[direction]} plus " if direction else ""
        return f"Shortcut. {prefix}{name} button"

    def _marquee(self, data):
        page, count = unpack_from("<2i", data, 0x338)
        if not 0 <= page < count <= 8:
            return None
        return OptionView(self.text(917), f"Page {page + 1} of {count}", hints=self.text(919))

    def read(self, parent):
        for kind in _PAUSE_CHILDREN.get(parent[8], ()):
            data = self.child(parent, kind)
            if not data or data[8] != 1:
                continue
            if kind == MARQUEE:
                return self._marquee(data)
            if kind == MOVES:
                return self._moves(data)
            if kind == DISPLAY:
                return self._display(data)
            if kind == TRAINING:
                return self._training(data)
            if kind == VERSUS:
                return self._versus(data)
            if kind == KEYBOARD:
                return self._keyboard(data)
            if kind == CONTROLLER:
                return self._controller(data)
        return None
