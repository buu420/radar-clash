"""Read the collection's Options screens from their live UI units.

Steam build 18370838. Main menu Options sets scene 9; aTitle then creates uUiOptions on unit line 0x18 and
the root creates one child screen on line 0x19 (System, Music, Network, PC Settings or Credits). Each screen
keeps its focus and values in the unit itself, and draws labels from fixed message tables in the image. This
module only formats what those units hold; it never writes to the game.
"""
from __future__ import annotations

from dataclasses import dataclass
import re
from struct import unpack_from
from typing import Mapping

OPTION_SCENE = 9  # sAppGame+0xD0240 while aTitle runs the Options branch

# Image-relative vtables of the Options screens.
OPTIONS = 0x8EAA88   # uUiOptions
SYSTEM = 0x8EAEA8    # uUiOptionSys
MUSIC = 0x8EAC98     # uUiOptionSnd
NETWORK = 0x8EA428   # uUiOptionNet
PC = 0x8EA878        # uUiOptionPC
CREDITS = 0x8E5A58   # uUiCredits

# Read sizes are the instance sizes registered with each class.
OPTION_SIZES = {OPTIONS: 0x340, SYSTEM: 0x410, MUSIC: 0x3C0, NETWORK: 0x400, PC: 0xBE0, CREDITS: 0x330}

# sAppGUI pointer. Its message formatter (0x52F50) fills the %d of message 416 from +0x26C, which the
# PC Settings confirmation (0x9CDF0) sets to the seconds left before the old display mode returns.
_GUI = 0x2EBBF18
_KEEP_SETTINGS = 416

# Message ids from the screens' tables; _TABLES pairs each with its image-relative address.
_ROOT_LABELS = (166, 167, 168, 169, 170)
_ROOT_HELP = (171, 172, 173, 174, 175)
_MUSIC_LABELS = (186, 187, 188, 189, 190, 164)
_MUSIC_HELP = (193, 194, 195, 196, 197, 165)
_SYSTEM_LABELS = (176, 495, 497, 499, 178, 164)
_SYSTEM_HELP = (177, 496, 498, 500, 181, 165, 185)
_SYSTEM_HINTS = (320, 321)
_SYSTEM_BUTTONS = (289, 290, 298, 295, 299, 296, 300, 297)
_PC_LABELS = (214, 215, 937, 164)
_PC_HELP = (219, 220, 938, 165)
_PC_DISPLAY = (216, 217, 218)
_PC_VSYNC = (914, 913)
_TABLES = (
    (0xA5A6D8, _ROOT_LABELS), (0xA5A6F0, _ROOT_HELP), (0xA5A710, _MUSIC_LABELS), (0xA5A728, _MUSIC_HELP),
    (0xA5A750, _SYSTEM_LABELS), (0xA5A768, _SYSTEM_HELP), (0xA5A788, _SYSTEM_HINTS),
    (0xA5A790, _SYSTEM_BUTTONS), (0xA5A698, _PC_LABELS), (0xA5A6A8, _PC_HELP), (0xA5A6B8, _PC_DISPLAY),
    (0xA5A6C8, _PC_VSYNC),
)

# The button icons the System screen draws for Menu, Start and Coin, in table order.
BUTTON_NAMES = ("Start", "Select", "Left bumper", "Right bumper", "Left trigger", "Right trigger",
                "Left stick click", "Right stick click")
_ICON_NAMES = {
    "BTN_START": "Start", "BTN_SELECT": "Select", "BTN_A": "A", "BTN_B": "B", "BTN_X": "X", "BTN_Y": "Y",
    "BTN_LB": "Left bumper", "BTN_RB": "Right bumper", "BTN_LT": "Left trigger", "BTN_RT": "Right trigger",
    "LSB": "Left stick click", "RSB": "Right stick click", "D_KEY": "D-pad", "LSRS": "Sticks",
}
# Network rows: type -> (label id, help id, number of values).
_NETWORK_ROWS = {0: (198, 201, 2), 1: (202, 203, 11), 2: (204, 205, 11), 3: (207, 213, 5), 4: (164, 165, 1)}


@dataclass(frozen=True, slots=True)
class OptionView:
    title: str
    focus: str
    visible: tuple[str, ...] = ()
    help: str = ""
    hints: str = ""


def clean(text: str) -> str:
    """Turn a collection message into speakable text."""
    def icon(match: re.Match) -> str:
        name = match.group(1)
        # Confirm and Back icons are followed by their own words in every hint string.
        return " " if name in ("DECIDE", "CANCEL") else f" {_ICON_NAMES.get(name, '')} "

    text = re.sub(r"<ICON ([A-Z0-9_]+)>", icon, text)
    return " ".join(re.sub(r"<[^>]*>", "", text).split())


def _i32(data: bytes, at: int) -> int:
    return unpack_from("<i", data, at)[0]


def _row(label: str, value: str) -> str:
    return f"{label}. {value}" if label and value else label or value


class OptionReader:
    def __init__(self, process, catalog, base: int | None = None):
        self.process = process
        self.catalog = catalog
        self.base = process.module_base if base is None else base
        self._verified: bool | None = None

    # -- helpers ---------------------------------------------------------------------------------------
    def _text(self, index: int) -> str:
        try:
            return clean(self.catalog[index]) if index >= 0 else ""
        except (IndexError, KeyError, TypeError):
            return ""

    def ready(self) -> bool:
        """Check that the label tables in the running image are the ones decoded for this build.

        A failed read is retried on the next call; a readable table with other values disables the reader.
        """
        if self._verified is None and self.base is not None:
            for offset, values in _TABLES:
                raw = self.process.read(self.base + offset, 4 * len(values))
                if len(raw) != 4 * len(values):
                    return False
                if unpack_from(f"<{len(values)}i", raw) != values:
                    self._verified = False
                    break
            else:
                self._verified = True
        return bool(self._verified)

    @staticmethod
    def _focus(data: bytes, cursor_at: int, count_at: int, expected: int | None = None) -> tuple[int, int] | None:
        if data[8] != 1:  # every Options screen takes input only in state 1
            return None
        cursor, count = _i32(data, cursor_at), _i32(data, count_at)
        if (expected is not None and count != expected) or not 0 <= cursor < count:
            return None
        return cursor, count

    # -- screens ---------------------------------------------------------------------------------------
    def _root(self, data: bytes) -> OptionView | None:
        focus = self._focus(data, 0x330, 0x334, len(_ROOT_LABELS))
        if focus is None:
            return None
        cursor, _ = focus
        rows = tuple(self._text(i) for i in _ROOT_LABELS)
        return OptionView(self._text(41), rows[cursor], rows, self._text(_ROOT_HELP[cursor]))

    def _system(self, data: bytes) -> OptionView | None:
        focus = self._focus(data, 0x330, 0x334, len(_SYSTEM_LABELS))
        if focus is None:
            return None
        cursor, _ = focus
        values = [_i32(data, 0x338 + 4 * row) for row in range(6)]
        counts = [_i32(data, 0x378 + 4 * row) for row in range(6)]
        policy_only = _i32(data, 0x3FC) < 1
        if counts[:4] != [14, 8, 8, 8] or counts[4] != (1 if policy_only else 2) or counts[5] != 1:
            return None
        if not (0 <= values[0] < 14 and all(0 <= values[row] < 8 for row in (1, 2, 3))):
            return None
        language = self._text(values[0]).split(" [", 1)[0]
        rows = [_row(self._text(_SYSTEM_LABELS[0]), language)]
        for row in (1, 2, 3):
            rows.append(_row(self._text(_SYSTEM_LABELS[row]), BUTTON_NAMES[values[row]]))
        hold = _i32(data, 0x400) & 3
        if hold:
            rows[1] = f"{rows[1]} {self._text(2679 + hold)}"
        if policy_only:
            rows.append(self._text(184))
        elif values[4] in (0, 1):
            rows.append(_row(self._text(_SYSTEM_LABELS[4]), self._text(179 + values[4])))
        else:
            return None
        rows.append(self._text(_SYSTEM_LABELS[5]))
        help_index = 6 if cursor == 4 and policy_only else cursor
        hints = [self._text(2679)] if cursor == 1 else []
        hints.append(self._text(_SYSTEM_HINTS[1 if cursor > 4 or (cursor == 4 and policy_only) else 0]))
        return OptionView(self._text(166), rows[cursor], tuple(rows), self._text(_SYSTEM_HELP[help_index]),
                          " ".join(h for h in hints if h))

    def _music(self, data: bytes) -> OptionView | None:
        focus = self._focus(data, 0x330, 0x334, len(_MUSIC_LABELS))
        if focus is None:
            return None
        cursor, _ = focus
        values = [_i32(data, 0x358 + 4 * row) for row in range(5)]
        counts = [_i32(data, 0x378 + 4 * row) for row in range(5)]
        if counts != [11, 11, 11, 11, 2] or not all(0 <= v < n for v, n in zip(values, counts)):
            return None
        rows = [_row(self._text(_MUSIC_LABELS[row]), f"{values[row]} of {counts[row] - 1}") for row in range(4)]
        rows.append(_row(self._text(_MUSIC_LABELS[4]), self._text(191 + values[4])))
        rows.append(self._text(_MUSIC_LABELS[5]))
        return OptionView(self._text(167), rows[cursor], tuple(rows), self._text(_MUSIC_HELP[cursor]))

    def _network(self, data: bytes) -> OptionView | None:
        focus = self._focus(data, 0x334, 0x338)
        if focus is None:
            return None
        cursor, count = focus
        if not 1 <= count <= 5:
            return None
        rows, helps = [], []
        for row in range(count):
            kind, value, values, label, help_id = (_i32(data, base + 4 * row)
                                                    for base in (0x33C, 0x35C, 0x37C, 0x3BC, 0x3DC))
            if _NETWORK_ROWS.get(kind) != (label, help_id, values) or not 0 <= value < values:
                return None
            if kind == 0:
                text = self._text(199 + value)
            elif kind in (1, 2):
                text = f"{value} of {values - 1}"
            elif kind == 3:
                text = self._text(208 + value)
            else:
                text = ""
            rows.append(_row(self._text(label), text))
            helps.append(help_id)
        return OptionView(self._text(168), rows[cursor], tuple(rows), self._text(helps[cursor]))

    def _resolution(self, data: bytes, index: int) -> str:
        # The screen keeps one display-mode string pointer per resolution index and draws the current one.
        pointer = unpack_from("<Q", data, 0x3D8 + 8 * index)[0]
        if not pointer:
            return ""
        for size in (32, 16):
            raw = self.process.read(pointer, size)
            if b"\0" in raw:
                text = raw.split(b"\0", 1)[0].decode("ascii", "ignore")
                return text if text.isprintable() else ""
        return ""

    def _pc(self, data: bytes) -> OptionView | None:
        focus = self._focus(data, 0x330, 0x334, len(_PC_LABELS))
        if focus is None:
            return None
        cursor, _ = focus
        values = [_i32(data, 0x338 + 4 * row) for row in range(3)]
        counts = [_i32(data, 0x358 + 4 * row) for row in range(3)]
        if (not 1 <= counts[0] <= 0x100 or counts[1:] != [len(_PC_DISPLAY), len(_PC_VSYNC)]
                or not all(0 <= v < n for v, n in zip(values, counts))):
            return None
        resolution = self._resolution(data, values[0])
        if not resolution:
            return None
        rows = (_row(self._text(_PC_LABELS[0]), resolution),
                _row(self._text(_PC_LABELS[1]), self._text(_PC_DISPLAY[values[1]])),
                _row(self._text(_PC_LABELS[2]), self._text(_PC_VSYNC[values[2]])),
                self._text(_PC_LABELS[3]))
        return OptionView(self._text(169), rows[cursor], rows, self._text(_PC_HELP[cursor]))

    def _credits(self, data: bytes) -> OptionView | None:
        # The roll is a layout animation; the screen accepts Back while it runs in state 1.
        if data[8] != 1:
            return None
        return OptionView(self._text(170), "", (), self._text(175))

    # -- public ----------------------------------------------------------------------------------------
    def read(self, units: Mapping[int, bytes]) -> OptionView | None:
        """Return the screen that currently owns input in the Options branch."""
        if not self.ready():
            return None
        children = ((SYSTEM, self._system), (MUSIC, self._music), (NETWORK, self._network),
                    (PC, self._pc), (CREDITS, self._credits))
        root = units.get(OPTIONS)
        if root:
            if len(root) < OPTION_SIZES[OPTIONS]:
                return None
            if root[8] == 1:
                return self._root(root)
            cursor = _i32(root, 0x330)
            if root[8] != 3 or not 0 <= cursor < len(children):
                return None
            children = (children[cursor],)
        for kind, reader in children:
            data = units.get(kind)
            if data:
                return reader(data) if len(data) >= OPTION_SIZES[kind] else None
        return None

    def dialog_text(self, message_id: int) -> str | None:
        """Fill the PC Settings keep-settings countdown that the dialog draws from sAppGUI."""
        if message_id != _KEEP_SETTINGS or self.base is None:
            return None
        raw = self.process.read(self.base + _GUI, 8)
        gui = unpack_from("<Q", raw)[0] if len(raw) == 8 else 0
        seconds = self.process.read(gui + 0x26C, 4) if gui else b""
        if len(seconds) != 4 or not 0 <= _i32(seconds, 0) <= 60:
            return None
        try:
            template = self.catalog[message_id]
        except (IndexError, KeyError, TypeError):
            return None
        return clean(template.replace("%d", str(_i32(seconds, 0))))
