"""Decode the player-facing state of the collection's CPS arcade games.

The original 68000 work RAM occupies FF0000–FFFFFF. Sources for the
individual game fields are the FBNeo training and hitbox scripts and the
cps2recomp game headers, cross-checked against collection data where possible.
"""

from dataclasses import dataclass
from re import DOTALL, compile as pattern


RAM_SIZE = 0x10000


@dataclass(frozen=True, slots=True)
class ArcadeFrame:
    phase: str
    signature: tuple[int, ...]
    timer: int | None
    x: tuple[float, float] | None = None
    health: tuple[int | None, int | None] = (None, None)
    meter: tuple[float | None, float | None] = (None, None)
    meter_label: str = ""
    label: tuple[str, str] = ("", "")
    extra: str = ""
    enemy_target: bool = False
    stage: int | None = None
    selection_steps: tuple[str, str] = ("", "")
    selection_title: str = "Character Select"
    movement_prompt: str = ""
    movement_visible: bool = False


@dataclass(frozen=True, slots=True)
class _Fighter:
    player: int
    round: int
    fighting: int
    state: int
    stage: int
    character: int
    health: int
    full_health: int
    gauge: int
    level: int
    roster: tuple[str, ...]
    choosing: int
    choose_size: int
    choose_clock: int
    anchor: int = 0
    on_point: int = 0


# Guest addresses are expressed as offsets within the FF0000 RAM block.
_FIGHTERS = {
    0: _Fighter(0x4000, 0x4800, 4, 0x4880, 0x488F, 0x50, 0x190, 0x8F, 0x194, 0x198,
                ("Wolverine", "Psylocke", "Colossus", "Cyclops", "Storm", "Iceman", "Spiral", "Silver Samurai",
                 "Omega Red", "Sentinel", "Juggernaut", "Magneto", "Akuma"), 0x4900, 2, 0x4910),
    1: _Fighter(0x4000, 0x4800, 8, 0x4880, 0x4893, 0x50, 0x190, 0x90, 0x194, 0x198,
                ("Spider-Man", "Captain America", "Hulk", "Iron Man", "Wolverine", "Psylocke", "Blackheart",
                 "Shuma-Gorath", "Juggernaut", "Magneto", "Dr. Doom", "Thanos"), 0x4920, 0x20, 0x491E, 0x8FA2),
    2: _Fighter(0x4000, 0x5000, 8, 0x5100, 0x5113, 0x52, 0x210, 0x90, 0x212, 0x214,
                ("Wolverine", "Cyclops", "Storm", "Rogue", "Gambit", "Sabretooth", "Juggernaut", "Magneto",
                 "Apocalypse", "Ryu", "Ken", "Chun-Li", "Dhalsim", "Zangief", "M. Bison", "Akuma", "Charlie",
                 "Cammy", "Chun-Li (Alpha)"), 0x5180, 0x20, 0x515E, 0xA014),
    3: _Fighter(0x3800, 0x4800, 8, 0x4900, 0x4913, 0x52, 0x250, 0x90, 0x252, 0x254,
                ("Apocalypse", "Cyclops", "Captain America", "Hulk", "Wolverine", "Shuma-Gorath", "Omega Red",
                 "Spider-Man", "Blackheart", "Ryu", "Ken", "Chun-Li", "Dhalsim", "Zangief", "M. Bison", "Akuma",
                 "Sakura", "Norimaro", "Dan", "Cyber-Akuma", "Mech-Zangief", "Dark Sakura", "Shadow", "U.S. Agent",
                 "Mephisto", "Armored Spider-Man"), 0x4980, 0x20, 0x495E, on_point=0x48C8),
    4: _Fighter(0x3000, 0x4000, 8, 0x4100, 0x4113, 0x52, 0x270, 0x90, 0x272, 0x274,
                ("Onslaught", "War Machine", "Captain America", "Hulk", "Wolverine", "Gambit", "Venom",
                 "Spider-Man", "Roll", "Ryu", "Captain Commando", "Chun-Li", "Jin", "Zangief", "Strider Hiryu",
                 "Morrigan", "Mega Man", "Onslaught", "Red Venom", "Orange Hulk", "Gold War Machine", "Shadow Lady",
                 "Lilith"), 0x4180, 0x30, 0x416E, on_point=0x40C8),
}

_GAUGE_LABELS = ("X-Power", "Infinity Gauge", "Hyper Combo Gauge", "Hyper Combo Gauge", "Hyper Combo Gauge")

# The original XMCOTA choosing screen orders the ten ordinary characters by its
# cursor table at 050AF0. Both installed variants have the same table.
_XMCOTA_CURSOR = (8, 6, 0, 0x10, 0x12, 0x0A, 4, 2, 0x0E, 0x0C)

# The A4 chooser records dispatch on their word at +4. The renderer also
# uses their opening byte to distinguish live rows from transitions.
_NORMAL_TURBO_AUTO = ("Normal", "Turbo", "Auto")
_MANUAL_EASY = ("Manual", "Easy")
_NORMAL_TURBO = ("Normal", "Turbo")
_CPS_SELECTION_MENUS = {
    1: {(4, 2): ("Mode Select", _NORMAL_TURBO_AUTO)},
    2: {(8, 5): ("Mode Select", _NORMAL_TURBO_AUTO)},
    3: {(8, 5): ("Mode Select", _MANUAL_EASY), (14, 8): ("Speed Select", _NORMAL_TURBO)},
    4: {(10, 6): ("Mode Select", _MANUAL_EASY), (16, 9): ("Speed Select", _NORMAL_TURBO)},
}
_MVSC_PARTNERS = (
    "Lou", "Juggernaut", "Magneto", "Psylocke", "Cyclops", "Colossus", "Unknown Soldier",
    "Ton Pooh", "Arthur", "Saki", "Miechele Heart", "Thor", "Storm", "Rogue", "Iceman",
    "Pure & Fur", "U.S. Agent", "Anita", "Devilot", "Jubilee", "Shadow", "Sentinel",
)


class _Ram:
    def __init__(self, data: bytes, offset: int, order: str) -> None:
        self.data = data
        self.offset = offset
        self.swap = int(order == "swap16")

    def byte(self, addr: int) -> int:
        return self.data[self.offset + (addr ^ self.swap)]

    def word(self, addr: int) -> int:
        return (self.byte(addr) << 8) | self.byte(addr + 1)

    def long(self, addr: int) -> int:
        return (self.word(addr) << 16) | self.word(addr + 2)

    def signed(self, addr: int) -> int:
        value = self.word(addr)
        return value - 0x10000 if value >= 0x8000 else value

    def work_pointer(self, addr: int) -> int | None:
        # Guest pointers have 24 address bits. Keep only pointers to work RAM.
        if self.byte(addr + 1) != 0xFF:
            return None
        return self.word(addr + 2)


def _name(profile: _Fighter, value: int) -> str:
    if value < 0 or value & 1 or value // 2 >= len(profile.roster):
        return ""
    return profile.roster[value // 2]


def _percent(value: int, full: int) -> int | None:
    return (value * 100 + full // 2) // full if 0 <= value <= full else None


def _special_partners(ram: _Ram, joined: int) -> tuple[str, str]:
    labels = ["", ""]
    if ram.byte(0x4140) >= 3:
        return "", ""
    # Traverse the live guest object list. The partner chooser and the
    # renderer share routine 0x58. Subtype 6 is the interactive roulette.
    pointer = ram.work_pointer(0xDA44)
    seen = set()
    for _ in range(min(ram.word(0xDA4C), 64)):
        if pointer is None or pointer in seen:
            break
        slot, alignment = divmod(pointer - 0x46BA, 0x70)
        if alignment or slot not in range(64):
            break
        seen.add(pointer)
        side = ram.byte(pointer + 2)
        phase = ram.word(pointer + 4)
        if (side in (0, 1) and joined & (1 << side) and not labels[side]
                and ram.word(pointer + 0x24) == 0x58 and ram.byte(pointer + 0x26) == 6
                and ram.work_pointer(pointer + 0x54) == 0x4140 and not ram.byte(pointer + 0x63)):
            if phase == 8:
                labels[side] = "Roulette"
            elif phase == 10:
                partner = ram.word(0x40D8 + side * 2)
                if partner % 4 == 0 and partner // 4 < len(_MVSC_PARTNERS):
                    labels[side] = _MVSC_PARTNERS[partner // 4]
        pointer = ram.work_pointer(pointer + 0x2C)
    return labels[0], labels[1]


def _selection(ram: _Ram, game: int, profile: _Fighter, joined: int) -> ArcadeFrame | None:
    clock = ram.word(profile.choose_clock)
    if game == 0:
        # XMCOTA counts frames in a word, 0x600 at the start of selection.
        if ram.word(0x4904) == 4 and ram.word(0x4906) == 4:
            if ram.byte(0x4893) != 0 or not 0 < clock <= 0x300:
                return None
            choices = ("Manual", "Automatic")
            focus = []
            for side in range(2):
                cursor = ram.byte(0x4918 + side * 2)
                active = (joined & (1 << side) and ram.byte(0x4003 + side * 0x400) == 1
                          and ram.byte(0x4919 + side * 2) == 0)
                focus.append(choices[cursor] if active and cursor < len(choices) else "")
            if any(focus):
                return ArcadeFrame("select", (joined, 4, 4), None, label=(focus[0], focus[1]),
                                   selection_title="Mode Select")
            return None
        choosing = ram.byte(0x4912)
        if choosing & ~joined:
            return None
        timer = None
    else:
        # Later titles count whole seconds and a separate per-frame byte.
        seconds, ticks = divmod(clock, 0x100)
        timer = seconds if 0 < seconds <= 0x32 and ticks <= 0x32 else None
        choosing = joined
        if game == 1:
            # MSH updates the per-side cursor only during this chooser substate.
            # Its completion mask removes a side after its final selection.
            if ram.word(0x4904) != 2 or ram.word(0x4906) != 0:
                return None
            choosing &= ~ram.byte(0x4910)

    labels = ["", ""]
    steps = ["", ""]
    markers = []
    for side in range(2):
        if not choosing & (1 << side):
            continue
        record = profile.choosing + side * profile.choose_size
        if game == 0:
            cursor = ram.byte(record)
            if cursor < len(_XMCOTA_CURSOR) and ram.byte(record + 1) == 1:
                labels[side] = _name(profile, _XMCOTA_CURSOR[cursor])
                markers.extend((side, cursor))
        elif ram.byte(record + 2) == side:
            step = ram.word(record + 4)
            picks = ram.byte(record + 3) if game >= 2 else 0
            drawn = ram.byte(record)
            roster_marker = 0 if game == 1 else 1 + picks * 2
            if picks < 2 and step == picks * 4 and drawn == roster_marker:
                character = ram.word(record + 0x0C)
                labels[side] = _name(profile, character)
                if game >= 2:
                    steps[side] = f"Fighter {picks + 1} of 2"
                markers.extend((side, step, character))
            elif (menu := _CPS_SELECTION_MENUS[game].get((step, drawn))) is not None:
                heading, choices = menu
                choice = ram.word(record + 0x0E)
                if choice % 2 == 0 and choice // 2 < len(choices):
                    steps[side], labels[side] = heading, choices[choice // 2]
                    markers.extend((side, step, choice))
    if game == 4:
        for side, partner in enumerate(_special_partners(ram, joined)):
            if partner:
                steps[side], labels[side] = "Special Partner", partner
    if not any(labels):
        return None
    active_steps = {step for step, label in zip(steps, labels) if label}
    title = next(iter(active_steps)) if len(active_steps) == 1 else ""
    if not title.endswith("Select") and title != "Special Partner":
        title = "Character Select"
    return ArcadeFrame("select", (joined, clock, *markers), timer,
                       label=(labels[0], labels[1]), selection_steps=(steps[0], steps[1]), selection_title=title)

def _meter(ram: _Ram, game: int, profile: _Fighter, player: int) -> float | None:
    level = ram.byte(player + profile.level)
    if game == 0:
        # The HUD displays level 1, level 2, or MAX. Its tier thresholds vary
        # by character, so read the level selected by the game's gauge code.
        return float(level + 1) if level <= 2 else None
    if level > 3:
        return None
    bar = ram.word(player + profile.gauge)
    if level == 3 or bar > 0x90:
        return float(level)
    return level + bar / 0x90

def _fighter(ram: _Ram, game: int, profile: _Fighter) -> ArcadeFrame | None:
    joined = ram.byte(profile.state + 1)
    if not ram.byte(profile.state) or joined not in (1, 2, 3):
        return None
    state = ram.word(profile.state + 4)
    if state == 4:
        return _selection(ram, game, profile, joined)
    if state != 8 or ram.byte(profile.round) != profile.fighting:
        return None

    if profile.anchor and ram.work_pointer(profile.anchor) != profile.player:
        return None
    first, second = profile.player, profile.player + 0x400
    if profile.on_point:
        left = ram.work_pointer(profile.on_point)
        right = ram.work_pointer(profile.on_point + 8)
        if left not in (first, first + 0x800) or right not in (second, second + 0x800):
            return None
        first, second = left, right
    if game < 2 and (ram.byte(first + 1) != 1 or ram.byte(second + 1) != 1):
        return None

    clock = ram.byte(profile.round + 8)
    tens, units = divmod(clock, 16)
    if tens > 9 or units > 9:
        return None
    timer = tens * 10 + units
    if timer == 0:
        return None

    hp1 = ram.signed(first + profile.health)
    hp2 = ram.signed(second + profile.health)
    health = (_percent(hp1, profile.full_health), _percent(hp2, profile.full_health))
    id1 = ram.word(first + profile.character)
    id2 = ram.word(second + profile.character)
    labels = (_name(profile, id1), _name(profile, id2))
    if None in health or not all(labels) or (hp1 == 0 and hp2 == 0):
        return None
    x1, x2 = ram.signed(first + 0x0C), ram.signed(second + 0x0C)
    y1, y2 = ram.signed(first + 0x10), ram.signed(second + 0x10)
    if max(abs(x1), abs(x2), abs(y1), abs(y2)) > 0x2000 or (x1, x2, y1, y2) == (0, 0, 0, 0):
        return None

    stage = ram.byte(profile.stage) & 0x0F
    signature = (stage, ram.word(profile.state + 6), clock, ram.byte(profile.round + 9),
                 first, second, id1, id2, x1, x2, y1, y2, hp1, hp2,
                 ram.word(first + profile.gauge), ram.word(second + profile.gauge),
                 ram.byte(first + profile.level), ram.byte(second + profile.level),
                 ram.long(first + 0x34), ram.long(second + 0x34))
    return ArcadeFrame("fight", signature, timer, (float(x1), float(x2)), health,
                       (_meter(ram, game, profile, first), _meter(ram, game, profile, second)),
                       _GAUGE_LABELS[game], labels, stage=stage)


_PUNISHER_STEP = 0x5ACE
_PUNISHER_ENEMIES = dict(enumerate((
    "Guardroid", "Leon", "Bakosu", "Yan Lee", "Hawke", "Bushwacker", "Red-Lamp", "Shone", "Max", "Jack",
    "Bruno Costa", "Kingpin", "Mizuki", "Midori", "Scully", "Gus", "Kolsky", "Cool", "Trench", "Jigsaw",
    "Gaullee", "Pretty Boy", "Bone Breaker",
), 2))
_PUNISHER_ENEMIES.update({
    0x3E: "Skinner", 0x3F: "B. Hannigan", 0x40: "Luis Allegre", 0x59: "Chrys", 0x5A: "Dean", 0x5B: "Jagger",
    0x5C: "Dylan", 0x5D: "Luna", 0x5E: "Misa", 0x5F: "Red", 0x60: "Saxon", 0x61: "Guardroid 2", 0x62: "Ruskin",
    0x63: "Wow-Cat", 0x64: "Bakosu", 0x65: "Bogart", 0x66: "Buddy", 0x67: "Smile Master",
})
_PUNISHER_ACTORS = range(0xA868, 0xB468, 0xC0)
_PUNISHER_GO_SLOTS = range(0xF068, 0xFC68, 0xC0)
_PUNISHER_GO_TEXT = {0: "", 4: "Go right.", 8: "Go left."}


def _punisher_go_state(ram: _Ram) -> tuple[int, int, int]:
    # The 68000 dispatches the GO tile renderer at 08EB26 from this object pool.
    for slot in _PUNISHER_GO_SLOTS:
        if not ram.byte(slot) or ram.long(slot + 0x72) != 0x08EB26:
            continue
        direction, blink = ram.word(slot + 8), ram.word(slot + 0x0A)
        between_flashes = blink == 4 and ram.word(slot + 0xBC) == 1
        if direction in (4, 8) and (blink in (8, 0x0C, 0x10) or between_flashes):
            return direction, blink, ram.word(slot + 0xBE)
        break
    return 0, 0, 0


def _enemy_panel(ram: _Ram, panel: int) -> tuple[int, int] | None:
    # The original HUD draws two player target panels and a separate boss panel.
    # Each uses an eight-entry ring. The renderer stores the name it drew at +48.
    state = ram.word(panel + 0x40)
    if state not in (4, 8, 0x0C, 0x18, 0x1C):
        return None
    enemy = ram.word(panel + 0x48)
    cursor = ram.word(panel + 0x44)
    if enemy not in _PUNISHER_ENEMIES or cursor > 0x38 or cursor % 8:
        return None
    if state in (0x0C, 0x18):
        cursor = (cursor - 8) & 0x3F
    record = panel + cursor
    if ram.word(record) != enemy:
        return None
    gauge = ram.word(record + 2)
    if gauge == 0xFFFF:
        return None
    full = min(((gauge & 0x7F) + 1) * 8, 0x220 if panel == 0x17B6 else 0x110)
    shown = ram.signed(record + (6 if state == 4 else 4))
    return enemy, (max(0, min(shown, full)) * 100 + full // 2) // full


def _enemy_position(ram: _Ram, enemy: int, player: int) -> tuple[float, float] | None:
    active = [actor for actor in _PUNISHER_ACTORS
              if ram.byte(actor) == 1 and ram.word(actor + 0x5C) == enemy and ram.signed(actor + 0x36) > 0]
    pointer = ram.word(player + 0x5E)
    if pointer in active:
        actor = pointer
    elif len(active) == 1:
        actor = active[0]
    else:
        return None
    player_x = ram.signed(player + 0x20)
    enemy_x = ram.signed(actor + 0x20)
    camera_x = ram.signed(0x7376)
    if not (0 <= enemy_x - camera_x < 384 and 0 <= player_x - camera_x < 384):
        return None
    return float(player_x), float(enemy_x)


def _punisher(ram: _Ram, player: int = 0) -> ArcadeFrame | None:
    joined = ram.byte(0x5B3E)
    step = ram.word(_PUNISHER_STEP)
    if joined not in (1, 2, 3) or not ram.byte(0x5B40) or step not in (8, 0x0C):
        return None
    stage = ram.byte(0x5BB9)
    if stage not in (0, 1, 2, 3, 4, 5, 7):
        return None
    # The camera's active player mask excludes the continue countdown.
    go_state = _punisher_go_state(ram) if ram.byte(0x5FA0) & joined else (0, 0, 0)
    direction, blink, _ = go_state
    prompt = _PUNISHER_GO_TEXT[direction]
    visible = blink in (8, 0x0C)
    if step == 0x0C:
        # Area changes keep the GO object running during the game's walk-in.
        if prompt:
            return ArcadeFrame("navigation", (joined, stage, step) + go_state, None,
                               stage=stage, movement_prompt=prompt, movement_visible=visible)
        return None
    if ram.word(0x735E) != 4:
        return None
    units, tens = ram.word(0x18AC), ram.word(0x18AE)
    ticks = ram.word(0x18AA)
    if units > 18 or tens > 18 or (units | tens) & 1 or ticks > 0xBF:
        return None
    timer = tens * 5 + units // 2
    if timer == 0:
        return None

    player1 = bool(joined & 1) and ram.byte(0x8E68) == 1
    player2 = bool(joined & 2) and ram.byte(0x8F68) == 1
    hp1 = ram.signed(0x8E9E) if player1 else -1
    hp2 = ram.signed(0x8F9E) if player2 else -1
    p1, p2 = _percent(hp1, 0x88), _percent(hp2, 0x88)
    if p1 is None and p2 is None:
        return None

    signature = (joined, stage, ticks, timer, ram.signed(0x8E88), ram.signed(0x8F88), hp1, hp2) + go_state
    first = p1 is not None and (player == 0 or p2 is None)
    own_panel = 0x1806 if first else 0x1856
    target = _enemy_panel(ram, own_panel) or _enemy_panel(ram, 0x17B6)
    if target is None:
        return ArcadeFrame("stage", signature, timer, health=(p1, p2),
                           label=("Punisher" if p1 is not None else "", "Nick Fury" if p2 is not None else ""),
                           stage=stage, movement_prompt=prompt, movement_visible=visible)
    enemy, enemy_health = target
    positions = _enemy_position(ram, enemy, 0x8E68 if first else 0x8F68) if enemy_health else None
    signature += (enemy, enemy_health, int(positions[1]) if positions is not None else -1)
    teammate, teammate_health = ("Nick Fury", p2) if first else ("Punisher", p1)
    extra = f"{teammate} health {teammate_health} percent." if teammate_health is not None else ""
    return ArcadeFrame("stage", signature, timer, x=positions, health=(p1 if first else p2, enemy_health),
                       label=("Punisher" if first else "Nick Fury", _PUNISHER_ENEMIES[enemy]),
                       extra=extra, enemy_target=True, stage=stage,
                       movement_prompt=prompt, movement_visible=visible)

_ORDERS = ("be", "swap16")
_FIGHT_LOCATORS = {
    "be": pattern(rb"(?=[\x01-\xff][\x01-\x03]..\x00[\x04\x08])", DOTALL),
    "swap16": pattern(rb"(?=[\x01-\x03][\x01-\xff]..[\x04\x08]\x00)", DOTALL),
}
_PUNISHER_LOCATORS = {"be": pattern(rb"\x00\x08"), "swap16": pattern(rb"\x08\x00")}


def find_arcade_ram(region: bytes, game: int) -> list[tuple[int, str]]:
    """Return plausible guest work RAM blocks contained in a host region."""
    if len(region) < RAM_SIZE:
        return []
    profile = _FIGHTERS.get(game)
    if game == 6:
        marker, patterns = _PUNISHER_STEP, _PUNISHER_LOCATORS
    elif profile is not None:
        marker, patterns = profile.state, _FIGHT_LOCATORS
    else:
        return []

    matches = []
    last = len(region) - RAM_SIZE
    for order, expression in patterns.items():
        for match in expression.finditer(region, marker, last + marker + 6):
            offset = match.start() - marker
            if offset > last:
                break
            ram = _Ram(region, offset, order)
            frame = _punisher(ram) if profile is None else _fighter(ram, game, profile)
            if frame is not None:
                matches.append((offset, order))
    return sorted(matches)


def decode_arcade(ram: bytes, game: int, order: str, player: int = 0) -> ArcadeFrame | None:
    """Decode a complete work RAM block, using the byte order from the locator."""
    if len(ram) != RAM_SIZE or order not in _ORDERS:
        return None
    data = _Ram(ram, 0, order)
    if game == 6:
        return _punisher(data, player)
    profile = _FIGHTERS.get(game)
    return _fighter(data, game, profile) if profile is not None else None
