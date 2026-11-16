"""Read-only MvC2 fight and roster state for the Steam collection."""

from collections.abc import Callable
from dataclasses import dataclass
from math import isfinite
from struct import pack, unpack_from

from mvcfc_access.arcade import ArcadeFrame


# NAOMI Export/Korea Rev A. See the byte-matched bulk_003.c and bulk_004.c
# and the frame dump contract in g-guthrie/mvc2-port-and-decomp.
_NAOMI = "naomi-rev-a"
_NAOMI_POOLS = (
    (0x2A9CC, pack("<8I", 0x0C0284CC, 0x0C2D6F84, 0x0C2D6F88, 0x0C1FBA00,
                   0x0C283E6C, 0x0C283FD5, 0x0C283FD6, 0x0C283FD7)),
    (0x2DC04, pack("<8I", 0x05A40524, 0x0C2D96A8, 0x0C2D96A9, 0x0C2FB158,
                   0x0C2D7088, 0x0C2FB15A, 0x0C02F894, 0x0C1C57B4)),
)
# NTSC-U Dreamcast code at 8C010030 and 8C010524 in marvelous2/build/bank01.asm.
_DREAMCAST_POOLS = (
    (0x10030, b"Lib Handle Start"),
    (0x10524, pack("<7I", 0x8C26823C, 0x8C2152D0, 0x8C2152CC, 0x8C21528A,
                   0x8C21528C, 0x8C26A963, 0x8C174DFC)),
)
_NAOMI_STATE = 0x2D6F88
_NAOMI_PLAYERS = 0x2D7088
_NAOMI_BATTLE = 0x2F8338
_SH4_STRIDE = 0x5A4
_FULL_HEALTH = 144

# Steam build 18370838. The native phase predicate anchors the three roots
# recovered from the running image. The host also verifies the executable hash.
_COLLECTION_PHASE_CHECK = 0x60B400
_COLLECTION_PHASE_CODE = bytes.fromhex(
    "48 8b 05 79 41 8d 02 80 38 02 75 12 80 78 01 01 75 0c "
    "80 78 02 02 75 06 b8 01 00 00 00 c3 33 c0 c3"
)
_COLLECTION_ROOTS = 0x2EDF560
_COLLECTION_PHASE = 0x3CB8
_COLLECTION_ACTORS = 0x3DB8
_COLLECTION_BATTLE = 0x324E0
_COLLECTION_STRIDE = 0x738
_COLLECTION_ROSTER = 0x33A08
_COLLECTION_ASSIST_CATEGORIES = 0xAACBF0
_ASSIST_NAMES = ("Alpha", "Beta", "Gamma")
_SPEED_NAMES = ("Normal", "Turbo")
# Renderer atlas packet 0x6D in AFS 0x345 points to the English type labels.
_ASSIST_CATEGORIES = (
    "Projectile Type", "Ground Type", "Expansion Type", "Dash Type", "Anti-air Type",
    "Variety Type", "Throw Type", "Air Throw Type", "Heal Type", "Enhance Type",
    "Capture Type", "Launcher Type", "Balance Type",
)

# Original character IDs from marvelous2/memory/pl_mem.asm. The text table
# combines the three Abyss forms, so it cannot be indexed by raw character ID.
_NAMES = (
    "Ryu", "Zangief", "Guile", "Morrigan", "Anakaris", "Strider Hiryu", "Cyclops", "Wolverine",
    "Psylocke", "Iceman", "Rogue", "Captain America", "Spider-Man", "Hulk", "Venom", "Doctor Doom",
    "Tron Bonne", "Jill", "Hayato", "Ruby Heart", "SonSon", "Amingo", "Marrow", "Cable", "Abyss",
    "Abyss", "Abyss", "Chun-Li", "Mega Man", "Roll", "Akuma", "B.B. Hood", "Felicia", "Charlie", "Sakura", "Dan",
    "Cammy", "Dhalsim", "M. Bison", "Ken", "Gambit", "Juggernaut", "Storm", "Sabretooth", "Magneto",
    "Shuma-Gorath", "War Machine", "Silver Samurai", "Omega Red", "Spiral", "Colossus", "Iron Man",
    "Sentinel", "Blackheart", "Thanos", "Jin", "Captain Commando", "Bone Claw Wolverine", "Servbot",
)


@dataclass(frozen=True, slots=True)
class Mvc2Frame:
    x: tuple[float, float]
    health: tuple[int, int]
    label: tuple[str, str]
    phase: tuple[int, int, int, int]
    freshness: int
    timer: int | None = None
    meter: tuple[float | None, float | None] = (None, None)
    meter_label: str = "hyper combo gauge"
    extra: str = ""
    enemy_target: bool = False


def find_mvc2_ram(region: bytes) -> list[tuple[int, str]]:
    """Locate RAM origins whose immutable bytes match a known reference image."""
    hits = []
    for revision, pools in ((_NAOMI, _NAOMI_POOLS), ("dreamcast-ntsc-u", _DREAMCAST_POOLS)):
        (anchor_offset, anchor), (check_offset, check) = pools
        index = region.find(anchor, anchor_offset)
        while index != -1:
            base = index - anchor_offset
            if region[base + check_offset:base + check_offset + len(check)] == check:
                hits.append((base, revision))
            index = region.find(anchor, index + 1)
    return sorted(hits)


def find_mvc2_actor_arrays(region: bytes) -> list[tuple[int, str]]:
    """Find fresh round actor-array candidates for comparison across live samples.

    Each candidate starts at the six-slot array. This test recognizes a data
    shape, so a match alone does not authorize decoding or confirm freshness.
    """
    hits = []
    for stride, health_offset, id_offset, revision in (
        (_SH4_STRIDE, 0x420, 0x52C, "sh4-actors"),
        (0x5B8, 0x434, 0x540, "ps2-actors"),
    ):
        full_health = pack("<h", _FULL_HEALTH)
        index = region.find(full_health, health_offset)
        while index != -1:
            base = index - health_offset
            if base + stride * 6 > len(region):
                break
            if base % 4 == 0 and all(
                region[slot + 2] == i % 2
                and region[slot + health_offset:slot + health_offset + 2] == full_health
                and region[slot + health_offset + 4:slot + health_offset + 6] == full_health
                and region[slot + id_offset] < 59
                for i, slot in enumerate(range(base, base + stride * 6, stride))
            ):
                hits.append((base, revision))
            index = region.find(full_health, index + 1)
    return sorted(hits)


def decode_mvc2(ram: bytes, revision: str) -> Mvc2Frame | None:
    """Decode only source-identified RAM and a reciprocal live point pair."""
    if revision != _NAOMI or len(ram) < _NAOMI_BATTLE + 0x5C:
        return None
    if any(ram[at:at + len(signature)] != signature for at, signature in _NAOMI_POOLS):
        return None
    phase = tuple(ram[_NAOMI_STATE:_NAOMI_STATE + 4])
    if phase != (2, 1, 2, 3):
        return None

    point_slots = {}
    for i in range(6):
        slot = _NAOMI_PLAYERS + i * _SH4_STRIDE
        health, = unpack_from("<h", ram, slot + 0x420)
        enemy, = unpack_from("<I", ram, slot + 0x20C)
        x, y = unpack_from("<ff", ram, slot + 0x34)
        char = ram[slot + 0x52C]
        if (ram[slot] and ram[slot + 2] == i % 2 and char < len(_NAMES)
                and 0 <= health <= _FULL_HEALTH and isfinite(x) and isfinite(y)):
            point_slots[slot] = (i % 2, enemy & 0x1FFFFFFF, x, health, char)

    pairs = []
    for slot, one in point_slots.items():
        side, enemy, *_ = one
        two = point_slots.get(enemy - 0x0C000000)
        if side == 0 and two is not None and two[:2] == (1, 0x0C000000 + slot):
            pairs.append((one, two))
    if len(pairs) != 1:
        return None

    one, two = pairs[0]
    freshness, = unpack_from("<I", ram, _NAOMI_STATE + 0x10)
    # The retail HUD reads these fields to draw timer digits, stock digits, and bar length.
    timer = ram[_NAOMI_BATTLE + 0x40]
    if timer > 99:
        timer = None
    bar1, bar2, stock1, stock2 = unpack_from("<hhBB", ram, _NAOMI_BATTLE + 0x56)
    return Mvc2Frame(
        x=(one[2], two[2]),
        health=((one[3] * 100 + 72) // _FULL_HEALTH, (two[3] * 100 + 72) // _FULL_HEALTH),
        label=(_NAMES[one[4]], _NAMES[two[4]]),
        phase=phase,
        freshness=freshness,
        timer=timer,
        meter=(_meter_level(stock1, bar1), _meter_level(stock2, bar2)),
    )


def _collection_roots(read: Callable[[int, int], bytes], image_base: int) -> tuple[int, bytes] | None:
    if (not image_base
            or read(image_base + _COLLECTION_PHASE_CHECK, len(_COLLECTION_PHASE_CODE)) != _COLLECTION_PHASE_CODE):
        return None
    roots = read(image_base + _COLLECTION_ROOTS, 0xD0)
    if len(roots) != 0xD0:
        return None
    work, phase_address = unpack_from("<Q24xQ", roots)
    if not 0x10000 <= work <= 0x00007FFFFFFF0000 or work % 8 or phase_address != work + _COLLECTION_PHASE:
        return None
    return work, roots


def read_collection_mvc2(read: Callable[[int, int], bytes], image_base: int) -> Mvc2Frame | None:
    """Read the Steam build's native work, phase and HUD data."""
    binding = _collection_roots(read, image_base)
    if binding is None:
        return None
    work, roots = binding
    phase_address = work + _COLLECTION_PHASE
    battle_address, = unpack_from("<Q", roots, 0xC8)
    if battle_address != work + _COLLECTION_BATTLE:
        return None
    phase_data = read(phase_address, 0x20)
    if len(phase_data) != 0x20 or phase_data[:4] != b"\x02\x01\x02\x03":
        return None
    battle = read(battle_address, 0x7C)
    if len(battle) != 0x7C or battle[0] != 4:
        return None
    actor_address = work + _COLLECTION_ACTORS
    actor_size = _COLLECTION_STRIDE * 6
    actors = read(actor_address, actor_size)
    if len(actors) != actor_size:
        return None
    # The team's first slot follows tag changes. Each actor also links to
    # the opposing point, which helps reject a snapshot taken mid-transition.
    points = unpack_from("<Q", battle, 0x20)[0], unpack_from("<Q", battle, 0x38)[0]
    positions, health, labels = [], [], []
    for side, point in enumerate(points):
        offset = point - actor_address
        slot, remainder = divmod(offset, _COLLECTION_STRIDE)
        if remainder or not 0 <= slot < 6 or slot % 2 != side:
            return None
        active, character, team = actors[offset:offset + 3]
        x, y = unpack_from("<ff", actors, offset + 0x50)
        opponent, = unpack_from("<Q", actors, offset + 0x2C0)
        hp, = unpack_from("<h", actors, offset + 0x578)
        if (not active or team != side or character >= len(_NAMES) or opponent != points[1 - side]
                or not 0 <= hp <= _FULL_HEALTH or not isfinite(x) or not isfinite(y)):
            return None
        positions.append(x)
        health.append((hp * 100 + _FULL_HEALTH // 2) // _FULL_HEALTH)
        labels.append(_NAMES[character])
    if read(phase_address, len(phase_data)) != phase_data or read(image_base + _COLLECTION_ROOTS, 8) != roots[:8]:
        return None
    freshness, = unpack_from("<I", phase_data, 0x1C)
    timer = battle[0x60]
    bar1, bar2, stock1, stock2 = unpack_from("<hhBB", battle, 0x76)
    return Mvc2Frame(
        x=(positions[0], positions[1]),
        health=(health[0], health[1]),
        label=(labels[0], labels[1]),
        phase=(2, 1, 2, 3),
        freshness=freshness,
        timer=timer if timer <= 99 else None,
        meter=(_meter_level(stock1, bar1), _meter_level(stock2, bar2)),
    )


def read_collection_mvc2_selection(read: Callable[[int, int], bytes], image_base: int) -> ArcadeFrame | None:
    """Read the character and assist highlights used by the roster renderer."""
    binding = _collection_roots(read, image_base)
    if binding is None:
        return None
    work, roots = binding
    phase_address = work + _COLLECTION_PHASE
    phase = read(phase_address, 0x9B)
    if len(phase) != 0x9B:
        return None
    if phase[:4] == b"\x02\x01\x02\x01":
        # The alternate dispatch skips the roster when either flag is set.
        if phase[0x8B] or phase[0x9A]:
            return None
    elif phase[:4] != b"\x02\x01\x01\x03":
        return None
    joined = phase[0x84] | phase[0x85]
    if joined not in (1, 2, 3):
        return None
    address = work + _COLLECTION_ROSTER
    rendered = read(address, 0x39)
    if len(rendered) != 0x39 or rendered[0x38]:
        return None
    labels = ["", ""]
    steps = ["", ""]
    characters = [-1, -1]
    assists = [-1, -1]
    slots = [-1, -1]
    speed = phase[0x89]
    speed_sides = 0
    for side in range(2):
        if not joined & (1 << side):
            continue
        if rendered[side] == 4:
            # Dispatch 7 accepts speed input in substate 2 after the panel opens.
            selector = read(work + _COLLECTION_ACTORS + side * _COLLECTION_STRIDE + 4, 3)
            if (len(selector) == 3 and selector[0] == 7 and selector[2] == 2
                    and rendered[2 + side] == 0x77 and speed < len(_SPEED_NAMES)):
                labels[side] = _SPEED_NAMES[speed]
                steps[side] = "Speed Select"
                speed_sides |= 1 << side
            continue
        # The renderer stores character ID + 1 for the visible roster cursor.
        # Locking the character clears this byte before opening the assist panel.
        character = rendered[0x30 + side] - 1
        if rendered[side] == 2 and character == -1:
            choice = _collection_assist(read, work, side, rendered[2 + side])
            if choice is not None:
                character, assists[side], slots[side] = choice
        if 0 <= character < len(_NAMES) and not 24 <= character <= 26:
            characters[side] = character
            labels[side] = _NAMES[character]
            if assists[side] >= 0:
                option = assists[side]
                labels[side] += f", assist type {_ASSIST_NAMES[option]}"
                category = read(image_base + _COLLECTION_ASSIST_CATEGORIES + character * 3 + option, 1)
                if len(category) == 1 and category[0] < len(_ASSIST_CATEGORIES):
                    labels[side] += f", {_ASSIST_CATEGORIES[category[0]]}"
                steps[side] = f"Assist Type for Fighter {slots[side] + 1}"
            elif (actor := _collection_select_actor(read, work, side, b"\x06\x01")) is not None:
                slot, _ = actor
                if not rendered[2 + side] & (1 << slot):
                    slots[side] = slot
                    steps[side] = f"Fighter {slot + 1} of 3"
    if not any(labels):
        return None
    if (read(address, len(rendered)) != rendered or read(phase_address, len(phase)) != phase
            or read(image_base + _COLLECTION_ROOTS, 8) != roots[:8]):
        return None
    freshness, = unpack_from("<I", phase, 0x1C)
    title = "Character Select"
    if speed_sides and characters == [-1, -1]:
        title = "Speed Select"
        steps = ["", ""]
    signature = (freshness, phase[2], phase[3], joined, *characters, *assists, *slots,
                 speed_sides, speed if speed_sides else -1)
    return ArcadeFrame("select", signature, None, label=(labels[0], labels[1]),
                       selection_steps=(steps[0], steps[1]), selection_title=title)


def _collection_select_actor(read: Callable[[int, int], bytes], work: int, side: int,
                             state: bytes) -> tuple[int, int] | None:
    selector_address = work + _COLLECTION_ACTORS + side * _COLLECTION_STRIDE
    selector = read(selector_address, 0x34)
    # Dispatch 6 runs the selector after states 4 and 5 build the portrait.
    if len(selector) != 0x34 or not selector.startswith(state, 4):
        return None
    slot, = unpack_from("<h", selector, 0x32)
    if not 0 <= slot < 3:
        return None
    actor = selector_address + slot * 2 * _COLLECTION_STRIDE
    if unpack_from("<Q", selector, 0x28)[0] != actor:
        return None
    return slot, actor


def _collection_assist(read: Callable[[int, int], bytes], work: int, side: int,
                       confirmed: int) -> tuple[int, int, int] | None:
    current = _collection_select_actor(read, work, side, b"\x06\x02\x01")
    if current is None:
        return None
    slot, actor = current
    if not confirmed & (1 << slot) or confirmed & (0x10 << slot):
        return None
    # The highlight checks the assist option at +0x655. Its panel uses the
    # confirmed character at +0x6C0 on the same actor.
    focus = read(actor + 0x655, 0x6C)
    if len(focus) != 0x6C or focus[0] >= len(_ASSIST_NAMES):
        return None
    return focus[-1], focus[0], slot


def _meter_level(stock: int, bar: int) -> float | None:
    if stock > 5 or not 0 <= bar <= 144:
        return None
    if stock == 5:
        return 5.0
    # A fill of 144 can be observed before the stock digit is advanced.
    return stock + min(bar, 143) / 144
