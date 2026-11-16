"""Read the collection's Museum, Fighter Awards and Online Play UI units."""
from __future__ import annotations

from struct import unpack_from

from mvcfc_access.option_state import OptionView, _i32, _row


MUSEUM = 0x8E9500
GALLERY = 0x8E9718
MUSIC = 0x8E9950
GALLERY_PLAYER = 0x8E60C0
MUSIC_PLAYER = 0x8ED828
AWARDS = 0x8E3C28
AWARD_STATS = 0x8E40D8
AWARD_TIPS = 0x8E4308
ONLINE = 0x8E9B78
RANKING = 0x8EC470
RANKING_BODY = 0x8EC680
MATCH_OPTIONS = 0x8E90B8
MATCH_STANDBY = 0x8E92F0
CUSTOM_MATCH = 0x8E5C88
CREATE_LOBBY = 0x8E5630
JOIN_LOBBY = 0x8E7D18
LOBBY_ID = 0x8E7390

PANEL_SIZES = {
    MUSEUM: 0x350, GALLERY: 0x340, MUSIC: 0x5A0, GALLERY_PLAYER: 0xC60, MUSIC_PLAYER: 0x5B0,
    AWARDS: 0x590, AWARD_STATS: 0x360, AWARD_TIPS: 0x340, ONLINE: 0x360, RANKING: 0x340,
    MATCH_OPTIONS: 0x370, MATCH_STANDBY: 0x350, CUSTOM_MATCH: 0x340,
    CREATE_LOBBY: 0x3A0, JOIN_LOBBY: 0x390, RANKING_BODY: 0x48F0,
}

# Draw tables in Steam build 18370838. Game lists are in collection order.
_TRACK_IDS = (2380, 2389, 2414, 2460, 2500, 2548, 2592, 2610)
_TRACK_ENDS = (*_TRACK_IDS[1:], 2634)
_PLAY_STAT_IDS = (2067, 2096, 2125, 2159, 2216, 2264, 2376)
_ONLINE_LABELS = (66, 67, 68, 69, 921, 923)
_ONLINE_HELP = (71, 72, 73, 74, 922, 924)


class MenuPanels:
    def __init__(self, process, text, child, table_value, games, collection):
        self.process = process
        self.text = text
        self.child = child
        self.table_value = table_value
        self.games = games
        self.albums = (collection, *games)

    def _list(self, title, ids, cursor, help_ids=()):
        if cursor not in range(len(ids)):
            return None
        names = tuple(self.text(i) for i in ids)
        help_text = self.text(help_ids[cursor]) if help_ids else ""
        return OptionView(self.text(title), names[cursor], names, help_text)

    def _album(self, data, title):
        cursor, count = unpack_from("<2i", data, 0x334)
        if data[8] == 1 and count == len(self.albums) and 0 <= cursor < count:
            return OptionView(self.text(title), self.albums[cursor], self.albums, self.text(838))
        return None

    def _gallery(self, data):
        if data[8] != 5:
            return self._album(data, 841)
        view = self.child(data, GALLERY_PLAYER)
        if not view or view[8] != 1:
            return None
        index, count = unpack_from("<2i", view, 0x330)
        if not 0 <= index < count <= 0x245:
            return None
        album, image = divmod(_i32(view, 0x340 + index * 4), 0x10000)
        if album not in range(len(self.albums)) or image >= 0x245:
            return None
        focus = _row(self.albums[album], f"Artwork {image + 1}")
        return OptionView(self.text(841), focus, hints=self.text(2656))

    def _music(self, data):
        if data[8] != 6:
            return self._album(data, 842)
        view = self.child(data, MUSIC_PLAYER)
        if not view or view[8] not in (1, 3, 4):
            return None
        album = _i32(view, 0x334)
        start, row, count = unpack_from("<3i", view, 0x33C)
        if not (album in range(len(self.albums)) and 0 <= row < 10 and 0 <= start <= start + row < count <= 0x10C):
            return None

        def track(index):
            key = unpack_from("<H", view, 0x370 + 2 * index)[0]
            group, number = divmod(key, 0x100)
            if group not in range(len(_TRACK_IDS)):
                return ""
            msg = _TRACK_IDS[group] + number
            if msg >= _TRACK_ENDS[group]:
                return ""
            return self.text(msg)

        names = tuple(track(i) for i in range(start, min(start + 10, count)))
        name = names[row] or f"Track {start + row + 1} of {count}"
        playing = (_i32(view, 0x348), _i32(view, 0x34C)) == (album, start + row)
        hint = self.text(848 if playing else 847)
        return OptionView(_row(self.text(842), self.albums[album]), name, names, hints=hint)

    def museum(self, data):
        if data[8] == 1 and _i32(data, 0x334) == 2:
            return self._list(39, (841, 842), _i32(data, 0x330), (844, 845))
        if data[8] == 4 and (gallery := self.child(data, GALLERY)):
            return self._gallery(gallery)
        if data[8] == 5 and (music := self.child(data, MUSIC)):
            return self._music(music)
        return None

    def awards(self, data):
        tab, game = unpack_from("<2i", data, 0x334)
        if tab not in (0, 1):
            return None
        if data[8] == 4 and (stats := self.child(data, AWARD_STATS)) and stats[8] == 1:
            game = _i32(stats, 0x330)
            return OptionView(self.text(868), self.games[game]) if game in range(len(self.games)) else None
        if data[8] == 5 and (tips := self.child(data, AWARD_TIPS)) and tips[8] == 1:
            index = _i32(tips, 0x330)
            # The native tip table contains a packed heading selector and message ID.
            packed = self.table_value(0xA50980, index, 39)
            if packed:
                return OptionView(self.text(870 if packed >> 16 else 1975), self.text(packed & 0xFFFF))
            return None
        if data[8] != 2:
            return None
        cursor, count = unpack_from("<2i", data, 0x354)
        if not 0 <= cursor < count <= (64 if tab else 40) or (tab and game not in range(len(self.games))):
            return None
        if tab:
            message = _PLAY_STAT_IDS[game] + cursor * 2
            title = _row(self.text(855), self.games[game])
            status = _i32(data, 0x46C + cursor * 4)
        else:
            message = 1977 + cursor * 2
            title = self.text(854)
            status = _i32(data, 0x35C + cursor * 4)
        name, description = self.text(message), self.text(message + 1)
        if status in (1, 2):
            name += (" " if name.endswith((".", "?", "!")) else ". ") + self.text(867)
        hints = self.text(862 if tab else 861)
        return OptionView(title, name, help=description, hints=hints)

    def _match_options(self, data):
        mode, cursor, count = unpack_from("<3i", data, 0x330)
        if mode not in (0, 1):
            return None
        title = 66 + mode
        if data[8] == 5 and (standby := self.child(data, MATCH_STANDBY)) and standby[8] == 1:
            selected, length = unpack_from("<2i", standby, 0x334)
            if length in (2, 3):
                return self._list(title, (787, 788, 789)[:length], selected, (790, 791, 792))
        if data[8] not in (1, 2) or count != 4 or cursor not in range(count):
            return None
        checked, game, version, cross_region, special = unpack_from("<5i", data, 0x340)
        if not (game in range(6) and version in range(3) and cross_region in range(2) and special in range(3)):
            return None
        mark = "Selected" if checked & (1 << game) else "Unselected"
        names = (
            _row(self.text(51), _row(self.games[game], mark)),
            _row(self.text(52), self.text(53 + version)),
            _row(self.text(82), self.text(83 + cross_region)),
            _row(self.text(86), self.text(87 + special)),
        )
        return OptionView(self.text(title), names[cursor], names)

    def _custom_match(self, data):
        if data[8] == 1 and _i32(data, 0x334) == 3:
            return self._list(68, (76, 77, 78), _i32(data, 0x330), (79, 80, 81))
        if data[8] == 3 and (form := self.child(data, CREATE_LOBBY)):
            return self._lobby_form(form, True)
        if data[8] == 4 and (form := self.child(data, JOIN_LOBBY)):
            return self._lobby_form(form, False)
        if data[8] == 5 and (lobby := self.child(data, LOBBY_ID)) and lobby[8] == 1:
            cursor, count = unpack_from("<2i", lobby, 0x350)
            digits = unpack_from("<6i", lobby, 0x334)
            if 0 <= cursor < count == len(digits) and all(digit in range(10) for digit in digits):
                number = " ".join(str(digit) for digit in digits)
                return OptionView(self.text(159), f"{number}. Digit {cursor + 1} of {count}", help=self.text(160))
            return OptionView(self.text(159), self.text(160))
        return None

    def _lobby_form(self, data, create):
        if not create and data[8] in (2, 3, 4):
            return OptionView(self.text(77), self.text(139))
        if data[8] != 1:
            return None
        cursor, count = unpack_from("<2i", data, 0x334)
        labels = (51, 52, 82, 91, 104, 86, 112, 124, 134, 108)
        if count != (10 if create else 6) or cursor not in range(count):
            return None
        values = unpack_from(f"<{count}i", data, 0x33C)
        bases = (0, 53, 83, 93 if create else 92, 105, 87, 113, 125, 135, 109)
        limits_at = 0x364 if create else 0x35C
        names = []
        for i, value in enumerate(values):
            limit = _i32(data, limits_at + 4 * i)
            shown = ""
            if i == 0 and value in range(len(self.games) + 1):
                shown = self.games[value - 1] if value else self.text(14)
            elif 0 < i and 0 <= value < limit <= 10:
                shown = self.text(bases[i] + value)
            names.append(_row(self.text(labels[i]), shown))
        return OptionView(self.text(76 if create else 77), names[cursor], tuple(names))

    def _leaderboard(self, data):
        kind, cursor, count = unpack_from("<3i", data, 0x330)
        games = (*self.games, self.games[-1] + " " + self.text(931))
        if kind not in (0, 1) or count not in (6, 8) or not 0 <= cursor < count:
            return None
        title = self.text(923 if kind else 69)
        if data[8] == 1:
            return OptionView(title, games[cursor], games[:count])
        if data[8] != 3 or not (body := self.child(data, RANKING_BODY)):
            return None
        title = _row(title, games[cursor])
        if body[8] in (1, 2, 3):
            return OptionView(title, self.text(139))
        if body[8] != 4:
            return None
        start, row, shown = unpack_from("<3i", body, 0x360)
        if shown == 0:
            return OptionView(title, self.text(832))
        if not 0 <= start <= start + row < shown <= 100:
            return None
        filters = ("All", "Friends")
        audience = _i32(body, 0x344)
        pointer = unpack_from("<Q", body, 0x418 + (start + row) * 0xB0)[0]
        name = self._ranking_name(pointer) if pointer else ""
        focus = _row(filters[audience] if audience in range(len(filters)) else "", name or f"Entry {start + row + 1}")
        return OptionView(title, focus)

    def _ranking_name(self, pointer):
        header = self.process.read(pointer, 8)
        if len(header) != 8:
            return ""
        _, length = unpack_from("<2i", header)
        if not 0 < length <= 128:
            return ""
        data = self.process.read(pointer + 8, length + 1)
        if len(data) != length + 1 or data[-1]:
            return ""
        return " ".join(data[:-1].decode("utf-8", "replace").split())

    def online(self, data):
        if data[8] == 2:
            cursor, count = unpack_from("<2i", data, 0x330)
            if 1 <= count <= len(_ONLINE_LABELS):
                ids = unpack_from(f"<{count}i", data, 0x338)
                if all(i in range(len(_ONLINE_LABELS)) for i in ids):
                    return self._list(38, tuple(_ONLINE_LABELS[i] for i in ids), cursor,
                                      tuple(_ONLINE_HELP[i] for i in ids))
        if data[8] in (5, 6) and (match := self.child(data, MATCH_OPTIONS)):
            return self._match_options(match)
        if data[8] == 7 and (custom := self.child(data, CUSTOM_MATCH)):
            return self._custom_match(custom)
        if data[8] == 8 and (board := self.child(data, RANKING)):
            return self._leaderboard(board)
        return None
