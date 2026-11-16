"""Read the collection's own active UI units and English message resource."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re
from struct import unpack_from
import zlib

from mvcfc_access.menu_panels import AWARDS, MATCH_OPTIONS, MUSEUM, ONLINE, PANEL_SIZES, MenuPanels
from mvcfc_access.option_state import OPTION_SCENE, OPTION_SIZES, OptionReader
from mvcfc_access.pause_state import GAME_SETTINGS, PAUSE_SIZES, PausePanels

_SGAME = 0xACD3A8
_EMU = 0xACD3A0
_SUNIT = 0x2EBBDF0
_SAREA = 0x2EBC0A0
_SAREA_VTABLE = 0x9279E0
_AGAME = 0x8DD460
_MAIN_PATH = 0x8E9030
_MAIN_PATH_BYTES = b"ui\\1_menu\\12_mainMenu\\main_menu_2\0"
_MAIN = 0x8E8E80
_TITLE = 0x8EDA70
_AGE = 0x8E7390
_CONSENT = 0x8E6A18
_SELECT = 0x8ED3E0
_PAUSE = 0x8EB750
_MODE = 0x8ED618
_DIALOG = 0x8E5020
_GAMES = (
    "X-Men: Children of the Atom", "Marvel Super Heroes", "X-Men vs. Street Fighter",
    "Marvel Super Heroes vs. Street Fighter", "Marvel vs. Capcom: Clash of Super Heroes",
    "Marvel vs. Capcom 2: New Age of Heroes", "The Punisher",
)
_MODES = ("Arcade", "Versus", "Training", "Training")
_PAUSE_LABELS = (245, 245, 917, 248, 222, 516, 560, 2671, 632, 632, 933, 249, 250, 251)
_STAGES = (0xA5A8B0, 0xA5A910, 0xA5A970, 0xA5A970, 0xA5A9C0, 0xA5AA10, 0xA5AAA0)
_TITLE_NAME = "MARVEL vs. CAPCOM Fighting Collection: Arcade Classics"

_MENU_SIZES = {
    _MAIN: 0x340,
    _TITLE: 0x340,
    _AGE: 0x360,
    _CONSENT: 0x350,
    _SELECT: 0x360,
    _PAUSE: 0x3C0,
    _MODE: 0x370,
    _DIALOG: 0x390,
    **OPTION_SIZES,
}
_ROOT_UNITS = {*_MENU_SIZES, MUSEUM, ONLINE}
_MENU_SIZES.update(PANEL_SIZES)
_MENU_SIZES.update(PAUSE_SIZES)


@dataclass(frozen=True, slots=True)
class NativeMenu:
    title: str = ""
    focus: str = ""
    visible: tuple[str, ...] = ()
    game: int | None = None
    mode: str | None = None
    local: bool = False
    in_game: bool = False
    announcement_id: int | None = None


def load_catalog(archive: Path) -> tuple[str, ...]:
    data = archive.read_bytes()
    if len(data) < 8:
        raise ValueError("Short collection message archive")
    magic, version, count = unpack_from("<4sHH", data)
    table_end = 8 + 80 * count
    if magic != b"ARC\0" or version != 7 or table_end > len(data):
        raise ValueError("Unsupported collection message archive")
    target = b"ui\\0_system\\00_font\\menu_eng"
    for index in range(count):
        name, kind, packed, flags, offset = unpack_from("<64sIIII", data, 8 + 80 * index)
        if name.split(b"\0", 1)[0] != target:
            continue
        if kind != 0x242BB29A or offset < table_end or offset + packed > len(data):
            raise ValueError("Invalid collection message entry")
        size = flags & 0x3FFFFFFF
        if size > 2_000_000:
            raise ValueError("Unexpected collection message size")
        blob = data[offset:offset + packed]
        if flags >> 30 == 1:
            inflater = zlib.decompressobj()
            blob = inflater.decompress(blob, size + 1)
            if not inflater.eof or inflater.unused_data:
                raise ValueError("Invalid collection message compression")
        if len(blob) != size or len(blob) < 40:
            raise ValueError("Invalid collection message size")
        sig, revision, _, _, _, keys, values, key_size, value_size, name_size = unpack_from("<4s9I", blob)
        value_at = 41 + name_size + 32 * keys + 256 * 8 + key_size
        if (sig != b"GMD\0" or revision != 0x10302 or keys != values
                or value_at + value_size != len(blob)):
            raise ValueError("Unsupported collection message table")
        entries = blob[value_at:].split(b"\0")
        if len(entries) != values + 1 or entries[-1]:
            raise ValueError("Invalid collection message records")
        return tuple(value.decode("utf-8") for value in entries[:-1])
    raise ValueError("Collection English messages unavailable")


def _i32(data: bytes, at: int) -> int:
    return unpack_from("<i", data, at)[0]


def _u64(data: bytes, at: int = 0) -> int:
    return unpack_from("<Q", data, at)[0]


def _clean(text: str) -> str:
    text = text.replace("<ICON DECIDE>", " Confirm ").replace("<ICON CANCEL>", " Back ")
    return " ".join(re.sub(r"<[^>]*>", "", text).split())


class NativeMenuReader:
    def __init__(self, process, game_dir: Path | None = None, catalog=None):
        self.process = process
        self.base = process.module_base
        self.ready = False
        if catalog is None:
            if game_dir is None:
                from mvcfc_access.win32 import current_executable

                game_dir = current_executable().parent
            catalog = load_catalog(game_dir / "nativeDX11x64" / "arc" / "pc" / "msg.arc")
        self.catalog = catalog
        self.options = OptionReader(process, catalog)
        self.panels = MenuPanels(process, self._text, self._child, self._table_value, _GAMES, _TITLE_NAME)
        self.pause_panels = PausePanels(process, catalog, self._text, self._child, self._table_value, _GAMES)

    def _text(self, index: int) -> str:
        try:
            return _clean(self.catalog[index]) if index >= 0 else ""
        except (IndexError, KeyError):
            return ""

    def _pointer(self, address: int) -> int:
        result = self.process.read(address, 8)
        return _u64(result) if len(result) == 8 else 0

    def _object(self, pointer: int, kind: int) -> bytes:
        if not pointer:
            return b""
        data = self.process.read(pointer, _MENU_SIZES[kind])
        if len(data) != _MENU_SIZES[kind] or _u64(data) != self.base + kind:
            return b""
        return data if (_i32(data, 0x10) & 7) in (1, 2) else b""

    def _child(self, parent: bytes, kind: int) -> bytes:
        child = self._object(_u64(parent, 0x2B0), kind)
        return child if child and not child[0x2A2] else b""

    def _table_value(self, rva: int, index: int, count: int) -> int:
        if index not in range(count):
            return 0
        data = self.process.read(self.base + rva + index * 4, 4)
        return _i32(data, 0) if len(data) == 4 else 0

    def _units(self, manager: int) -> dict[int, bytes]:
        # sUnit::register appends to a group of doubly linked active units.
        # Collection menus use groups 0x18 through 0x1C, and aGame puts pause in group 3.
        start = 0x58 + 0x18 * 0x30
        heads = self.process.read(manager + start, 0xC8)
        if len(heads) != 0xC8:
            return {}
        found = {}
        groups = [(i, _u64(heads, (i - 0x18) * 0x30)) for i in range(0x1C, 0x17, -1)]
        groups.append((3, self._pointer(manager + 0x58 + 3 * 0x30)))
        for group, pointer in groups:
            seen = set()
            for _ in range(16):
                if not pointer or pointer in seen:
                    break
                seen.add(pointer)
                header = self.process.read(pointer, 0x28)
                if len(header) != 0x28 or ((_i32(header, 0x10) >> 3) & 0x7F) != group:
                    break
                kind = _u64(header) - self.base
                if kind in _ROOT_UNITS and kind not in found:
                    unit = self._object(pointer, kind)
                    if unit:
                        found[kind] = unit
                pointer = _u64(header, 0x20)
        return found

    def _age(self, data: bytes) -> NativeMenu | None:
        digits = self._age_digits(data)
        if digits is None or data[8] != 1:
            return None
        cursor = _i32(data, 0x350)
        if cursor not in (0, 1):
            return None
        digit = ("first", "second")[cursor]
        left, right = digits
        return NativeMenu(self._text(902), f"Age digits {left} and {right}, {digit} digit selected",
                          (self._text(903),))

    @staticmethod
    def _age_digits(data: bytes) -> tuple[int, int] | None:
        if not data or _i32(data, 0x330) != 2 or _i32(data, 0x354) != 2:
            return None
        left, right = (_i32(data, offset) for offset in (0x334, 0x338))
        return (left, right) if 0 <= left <= 9 and 0 <= right <= 9 else None

    def _consent(self, data: bytes) -> NativeMenu | None:
        if not data or data[8] != 1 or _i32(data, 0x344) != 3:
            return None
        heading, _, body = self.catalog[899].partition("\n")
        heading = _clean(heading)
        body = _clean(body.replace("\ufffd", "'"))
        if _i32(data, 0x330) == 0:
            body = f"{body} {self._text(900)}".strip()
        cursor = _i32(data, 0x340)
        if not data[0x348]:
            return NativeMenu(heading, "Scroll down to reach the choices. Shift F8 reads the full notice.", (body,))
        if not 0 <= cursor < 3:
            return None
        choices = tuple(self._text(i) for i in (31, 29, 30))
        return NativeMenu(heading, choices[cursor], (*choices, body))

    def _dialog(self, data: bytes, age: bytes) -> NativeMenu | None:
        if data[8] not in (0, 1):
            return None
        message_id = _i32(data, 0x370)
        timed_message = self.options.dialog_text(message_id)
        message = timed_message or self._text(message_id)
        if not message:
            return None
        if message_id == 904:
            digits = self._age_digits(age)
            if digits is not None:
                message = message.replace("%02d", f"Age digits {digits[0]} and {digits[1]}.")
            else:
                message = message.replace("%02d", "").strip()
        else:
            message = re.sub(r"%[-+0-9.]*[sdif]", "", message).strip()
        count = _i32(data, 0x364)
        index = _i32(data, 0x38C)
        if not 0 <= count <= 3:
            return None
        choices = tuple(self._text(_i32(data, 0x33C + offset * 4)) for offset in range(count))
        focus = choices[index] if 0 <= index < len(choices) else ""
        return NativeMenu(message, focus, choices, announcement_id=message_id if timed_message else None)

    def _select(self, data: bytes) -> NativeMenu | None:
        if data[8] == 5 and (settings := self._child(data, GAME_SETTINGS)):
            return self._panel(self.pause_panels.game_settings(settings))
        if data[8] == 6:
            return self._panel(self.pause_panels.controls(data))
        if data[8] != 1 or _i32(data, 0x334) != 3:
            return None
        index, game, variant, player = (_i32(data, offset) for offset in (0x330, 0x338, 0x33C, 0x340))
        if not (game in range(7) and index in range(3)):
            return None
        variant_name = self._text(53 + variant) if variant in (0, 1) else ""
        player_name = self._text(57 + player) if player in range(4) else ""
        visible = (f"{self._text(51)}. {_GAMES[game]}",
                   f"{self._text(52)}. {variant_name}", f"{self._text(56)}. {player_name}")
        return NativeMenu(self._text(50), visible[index], visible, game=game, local=True)

    def _mode(self, data: bytes) -> NativeMenu | None:
        if data[8] != 1:
            return None
        game, index, count = (_i32(data, offset) for offset in (0x330, 0x338, 0x33C))
        if not (game in range(7) and 1 <= count <= len(_MODES) and 0 <= index < count):
            return None
        ids = tuple(_i32(data, 0x340 + i * 4) for i in range(count))
        if any(i not in range(len(_MODES)) for i in ids):
            return None
        names = tuple(self._text(2666 + i) for i in ids)
        return NativeMenu(self._text(2664), names[index], names, game, _MODES[ids[index]], local=True)

    def _options(self, units: dict[int, bytes]) -> NativeMenu | None:
        consent = units.get(_CONSENT)
        if consent and (view := self._consent(consent)) is not None:
            return view
        return self._panel(self.options.read(units))

    @staticmethod
    def _panel(view, game=None, mode=None, local=False) -> NativeMenu | None:
        if view is None:
            return None
        details = tuple(part for part in (view.help, view.hints) if part)
        return NativeMenu(view.title, view.focus, view.visible + details, game, mode, local)

    def _local_emulator(self, context: int) -> tuple[int, str, bytes] | None:
        # sArea publishes the current aGame after its load and start functions return.
        # The offline aTitle handoff keeps scene 4. Attract uses scene 1 and online
        # paths have a distinct scene/origin or emulation flags.
        area = self._pointer(self.base + _SAREA)
        if self._pointer(area) != self.base + _SAREA_VTABLE:
            return None
        entries = self.process.read(area + 0x703C, 0x4C)
        if len(entries) != 0x4C or _u64(entries, 4):
            return None
        count = _i32(entries, 0)
        if count not in range(1, 9):
            return None
        active = self.process.read(_u64(entries, 0xC + 8 * (count - 1)), 0x39)
        if len(active) != 0x39 or _u64(active) != self.base + _AGAME or active[0x38] != 1:
            return None
        emu = self.process.read(self._pointer(self.base + _EMU), 0x84C)
        selection = self.process.read(context + 0x1AC, 4)
        if len(emu) != 0x84C or len(selection) != 4:
            return None
        game = _i32(emu, 8)
        if (game not in range(7) or game != _i32(selection, 0)
                or any(_i32(emu, i) for i in (0x7B4, 0x7BC, 0x7C8, 0x7F8))):
            return None
        modes = {(0, 0): "Arcade", (0, 1): "Versus", (1, 0): "Training", (2, 0): "Training"}
        mode = modes.get((_i32(emu, 0x828), _i32(emu, 0x80C)))
        if mode is None or (game == 6 and mode == "Training"):
            return None
        return game, mode, emu

    def _pause(self, data: bytes, game: int, mode: str, emu: bytes) -> NativeMenu | None:
        if _i32(data, 0x39C) != game:
            return None
        if data[8] != 2:
            return self._panel(self.pause_panels.read(data), game, mode, local=True)
        if _i32(data, 0x330) != 0:
            return None
        cursor, count = (_i32(data, offset) for offset in (0x338, 0x33C))
        if not 0 <= cursor < count <= 10:
            return None
        choices = []
        for i in range(count):
            item = _i32(data, 0x344 + i * 4)
            if item not in range(len(_PAUSE_LABELS)):
                return None
            name = self._text(_PAUSE_LABELS[item])
            if item in (8, 10):
                stage = _i32(emu, 0x848)
                index = stage if item == 10 else stage - 1
                value = self._text(580 if mode == "Versus" else 164) if item == 8 and stage == 0 else ""
                if 0 <= index < min(16, _i32(data, 0x3AC)):
                    pointer = self._pointer(self.base + _STAGES[game] + 8 * index)
                    if self.base <= pointer < self.base + 0xAC0000:
                        value = self.process.read(pointer, 96).split(b"\0", 1)[0].decode("ascii", "ignore")
                if value:
                    name = f"{name}. {value}"
            choices.append(name)
        return NativeMenu(self._text(244), choices[cursor], tuple(choices), game, mode, local=True)

    def read(self) -> NativeMenu | None:
        if self.base is None:
            return None
        if not self.ready:
            self.ready = self.process.read(self.base + _MAIN_PATH, len(_MAIN_PATH_BYTES)) == _MAIN_PATH_BYTES
            if not self.ready:
                return None
        manager = self._pointer(self.base + _SUNIT)
        context = self._pointer(self.base + _SGAME)
        if not manager or not context:
            return None
        state = self.process.read(context + 0xD0240, 0xE4)
        if len(state) != 0xE4:
            return None
        scene, origin = _i32(state, 0), _i32(state, 0xE0)
        units = self._units(manager)
        main = units.get(_MAIN)
        age = self._object(_u64(main, 0x2B0), _AGE) if main and main[8] == 1 else b""
        dialog = units.get(_DIALOG)
        if dialog:
            modal = self._dialog(dialog, age)
            if modal:
                return modal
        if scene == 3:
            if not main:
                return None
            if main[8] == 1:
                return self._age(age)
            if main[8] == 2:
                return self._consent(self._object(_u64(main, 0x2B0), _CONSENT))
            if main[8] == 8 and (awards := self._child(main, AWARDS)):
                return self._panel(self.panels.awards(awards))
            if main[8] == 6 and _i32(main, 0x334) == 6:
                index = _i32(main, 0x330)
                if 0 <= index < 6:
                    return NativeMenu(self._text(36), self._text(37 + index),
                                      tuple(self._text(i) for i in range(37, 43)))
        if scene == 4 and origin in (0, 1):
            mode = units.get(_MODE)
            if mode and (view := self._mode(mode)) is not None:
                return view
            select = units.get(_SELECT)
            if select and (view := self._select(select)) is not None:
                return view
            if origin != 0:
                return None
            local = self._local_emulator(context)
            pause = units.get(_PAUSE)
            if local is not None and pause:
                game, mode_name, emu = local
                if pause[8]:
                    return self._pause(pause, game, mode_name, emu)
                if not (_i32(emu, 0x77C) or _i32(emu, 0x780)):
                    return NativeMenu(game=game, mode=mode_name, local=True, in_game=True)
        if scene == 2:
            title = units.get(_TITLE)
            if title and title[8] == 1:
                return NativeMenu(_TITLE_NAME, self._text(35))
        if scene == OPTION_SCENE:
            return self._options(units)
        if scene == 8 and origin in (1, 2) and (museum := units.get(MUSEUM)):
            return self._panel(self.panels.museum(museum))
        if scene == 6 and (online := units.get(ONLINE)):
            if online[8] in (5, 6) and (match := self._child(online, MATCH_OPTIONS)) and match[8] == 3:
                if settings := self._child(match, GAME_SETTINGS):
                    return self._panel(self.pause_panels.game_settings(settings))
            return self._panel(self.panels.online(online))
        return None
