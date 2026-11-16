"""Read active game state using the collection's own emulator bindings."""
from struct import unpack, unpack_from

from mvcfc_access import mvc2
from mvcfc_access.arcade import ArcadeFrame, RAM_SIZE, decode_arcade
from mvcfc_access.session import Freshness

_EMULATOR = 0xACD3A0
_CPS_ROOTS = 0xCD6350
_CPS_BOARD = 0x500800
_CPS_RAM = 0xFF0000


def read_collection_cps(read, base, game, player=0):
    """Read the M68000 work RAM installed by the active CPS1/CPS2 board."""
    if not base or game not in (0, 1, 2, 3, 4, 6):
        return None
    emulator = read(base + _EMULATOR, 8)
    roots = read(base + _CPS_ROOTS, 16)
    if len(emulator) != 8 or len(roots) != 16:
        return None
    ctx, = unpack("<Q", emulator)
    board, cpu = unpack("<QQ", roots)
    if not ctx or not 0x10000 <= cpu <= 0x00007FFFFFFF0000 or board != cpu + _CPS_BOARD:
        return None
    selected = read(ctx + 8, 0xD0)
    if (len(selected) != 0xD0 or unpack_from("<i", selected, 0)[0] != game
            or unpack_from("<Q", selected, 0xC8)[0] != cpu):
        return None
    work = cpu + _CPS_RAM
    binding = read(board + 0x38, 8)
    if len(binding) != 8 or unpack("<Q", binding)[0] != work:
        return None
    ram = read(work, RAM_SIZE)
    if (len(ram) != RAM_SIZE or read(base + _CPS_ROOTS, 16) != roots
            or read(ctx + 8, 4) != selected[:4] or read(ctx + 0xD0, 8) != selected[0xC8:]):
        return None
    # Both board setup functions install native little-endian 16-bit handlers
    # for the same RAM. Undo the byte swap when addressing guest bytes.
    return decode_arcade(ram, game, "swap16", player)


class Sampler:
    def __init__(self, process):
        self.process = process
        self.module_base = process.module_base
        self.freshness = Freshness()
        self.game: int | None = None

    def reset(self, game: int | None) -> None:
        self.game = game
        self.freshness = Freshness()

    def read(self, now: float, player: int = 0):
        if self.game is None:
            return None
        read = self.process.read
        base = self.module_base
        game = self.game
        if game == 5:
            view = mvc2.read_collection_mvc2(read, base)
            if view is None:
                view = mvc2.read_collection_mvc2_selection(read, base)
        else:
            view = read_collection_cps(read, base, game, player)
        if isinstance(view, ArcadeFrame):
            if view.phase == "select":
                # A valid chooser stays readable while its timer or cursor stands still.
                self.freshness.observe(None, now)
                return view
            signature = view.signature
        elif view is not None:
            signature = (view.freshness, view.x, view.health, view.meter)
        else:
            signature = None
        return view if self.freshness.observe(signature, now) else None
