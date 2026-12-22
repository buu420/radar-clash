"""Foreground accessibility worker loaded by the collection at Steam startup."""
from __future__ import annotations

from contextlib import ExitStack
from hashlib import file_digest
import logging
from pathlib import Path
from threading import Event, Thread
import time

from mvcfc_access.arcade import ArcadeFrame
from mvcfc_access.cues import BattleView, CueState
from mvcfc_access.mvc2 import Mvc2Frame
from mvcfc_access.native_state import NativeMenu, NativeMenuReader
from mvcfc_access.sampler import Sampler
from mvcfc_access.session import LOCAL_MODES
from mvcfc_access.win32 import Beacon, EXE, IMAGE_HASH, ReadOnlyProcess, Speech, current_executable, key_down


LOG = logging.getLogger("mvcfc")
CONTROL, SHIFT = 0x11, 0x10
F5, F6, F7, F8, F9 = range(0x74, 0x79)
GuestRequest = tuple[int, str, int, int]
GuestSample = tuple[GuestRequest | None, float, ArcadeFrame | Mvc2Frame | None]


def menu_text(view: NativeMenu, expanded: bool = False, include_title: bool = True) -> str:
    items = []
    if include_title and view.title:
        items.append(view.title)
    if view.focus and view.focus not in items:
        items.append(view.focus)
    if expanded:
        items.extend(option for option in view.visible if option and option not in items)
    return " ".join(part if part.endswith((".", "?", "!")) else part + "." for part in items)


class NativeControls:
    def __init__(self, speech: Speech, beacon: Beacon) -> None:
        self.speech = speech
        self.beacon = beacon
        self.cues = CueState()
        self.auto_menu = True
        self.menu: NativeMenu | None = None
        self._combat: tuple[int, str] | None = None
        self._generation = 0
        self._pressed: set[int] = set()
        self._last_menu_key = None
        self._has_announced_menu = False
        self._menu_missing = False
        self._menu_retry_after = 0.0
        self._last_spoke = float("-inf")
        self._protect_speech_until = 0.0
        self._auto_combat_after = 0.0
        self._guest_at = None
        self._selection: NativeMenu | None = None
        self._selection_at = float("-inf")
        self._spoken_selection = None
        self._movement_prompt = ""
        self._movement_spoken = False
        self._has_announced_movement = False
        self._round = 0
        self._stage = self._timer = None

    @property
    def request(self) -> GuestRequest | None:
        if self._combat is None:
            return None
        game, mode = self._combat
        player = self.cues.player if game == 6 else 0
        return game, mode, self._generation, player

    def _speak(self, message: str, now: float, protect: float = 0.6) -> bool:
        if not self.speech.say(message):
            return False
        # Speech can contain personal values from the game's dialogs.
        self._last_spoke = now
        duration = max(protect, min(3.5, len(message) / 22)) if protect else 0.0
        self._protect_speech_until = now + duration
        return True

    def _clear_guest(self, now: float, keep_recent_selection: bool = False) -> None:
        self.cues.update(None, now)
        self.beacon.stop()
        self._selection = None
        self._guest_at = None
        self._movement_prompt = ""
        self._movement_spoken = False
        if not keep_recent_selection:
            self._spoken_selection = None

    def sync_keys(self, down: set[int]) -> None:
        self._pressed = down

    def lose_focus(self, now: float) -> None:
        self.observe(None, now)
        self._last_menu_key = None
        self._menu_retry_after = 0.0
        if now - self._last_spoke < 2.0 or now < self._protect_speech_until:
            self.speech.stop()
            self._last_spoke = float("-inf")
            self._protect_speech_until = 0.0

    def observe(self, view: NativeMenu | None, now: float) -> None:
        combat = None
        if view is not None and view.local and view.in_game and view.game in range(7) and view.mode in LOCAL_MODES:
            combat = view.game, view.mode
        if combat != self._combat:
            self._combat = combat
            self._generation += 1
            self._round = 0
            self._stage = self._timer = None
            self._clear_guest(now)

        if view is None or not (view.title or view.focus or view.visible):
            self.menu = None
            if self._menu_missing or view is not None:
                self._last_menu_key = None
                self._menu_retry_after = 0.0
            self._menu_missing = True
            return

        self.menu = view
        self._menu_missing = False
        heading = view.announcement_id if view.announcement_id is not None else view.title
        key = heading, view.focus, view.game, view.mode
        if key == self._last_menu_key or now < self._menu_retry_after:
            return
        include_title = self._last_menu_key is None or self._last_menu_key[0] != heading
        message = menu_text(view, include_title=include_title)
        if self.auto_menu and message:
            if not self._speak(message, now):
                self._menu_retry_after = now + 0.4
                return
            if not self._has_announced_menu:
                LOG.info("First native menu announcement accepted by Prism.")
                self._has_announced_menu = True
        self._last_menu_key = key

    def guest(self, sample: GuestSample, now: float) -> None:
        request, at, view = sample
        if request is None or request != self.request or view is None or now - at > 0.32:
            if self._guest_at is not None:
                keep_selection = request == self.request and now - self._selection_at < 0.14
                self._clear_guest(now, keep_selection)
            elif now - self._selection_at >= 0.14:
                self._spoken_selection = None
            return
        if at == self._guest_at:
            return
        self._guest_at = at
        if view.phase == "select":
            self.cues.update(None, now)
            self.beacon.stop()
            self._observe_selection(view, now)
            return

        self._selection = None
        self._spoken_selection = None
        game, mode, generation, player = request
        if game == 6 and isinstance(view, ArcadeFrame):
            self._observe_movement(view, now)
            if view.phase == "navigation":
                self.cues.update(None, now)
                self.beacon.stop()
                return
        status = view.extra
        if view.timer is not None and mode != "Training":
            status = f"{status} Time {view.timer}.".strip()
        stage = getattr(view, "stage", None)
        if stage != self._stage or (view.timer is not None and self._timer is not None and view.timer > self._timer + 8):
            self._round += 1
        self._stage, self._timer = stage, view.timer
        battle = BattleView((game, generation, self._round, player), view.x, view.health, view.meter,
                            view.meter_label, view.label, status, view.enemy_target)
        allow_speech = now >= max(self._auto_combat_after, self._protect_speech_until)
        messages = self.cues.update(battle, at, allow_speech)
        if messages:
            self._speak(" ".join(messages), now, 0.0)
            self._auto_combat_after = now + 0.65

    def _speak_movement(self, now: float, protect: float = 0.6) -> None:
        if self._speak(self._movement_prompt, now, protect):
            self._movement_spoken = True
            if not self._has_announced_movement:
                LOG.info("First native Punisher movement prompt accepted by Prism.")
                self._has_announced_movement = True

    def _observe_movement(self, view: ArcadeFrame, now: float) -> None:
        if view.movement_prompt != self._movement_prompt:
            self._movement_prompt = view.movement_prompt
            self._movement_spoken = False
        if (self._movement_prompt and view.movement_visible and not self._movement_spoken
                and now >= self._protect_speech_until):
            self._speak_movement(now)

    def _observe_selection(self, view: ArcadeFrame, now: float) -> None:
        title = view.selection_title

        def with_side(side: int, step: str, value: str) -> str:
            if step == title:
                step = ""
            return ". ".join(part for part in (f"Player {side + 1}", step, value) if part)

        sides = tuple(zip(view.selection_steps, view.label))
        focus = ". ".join(with_side(i, step, value) for i, (step, value) in enumerate(sides) if value)
        self._selection = NativeMenu(title, focus, (view.extra,) if view.extra else ())
        self._selection_at = now
        previous = self._spoken_selection
        current = title, sides
        if current == previous or self.menu is not None:
            return
        if previous is None or previous[0] != title:
            message = menu_text(self._selection)
        else:
            old_sides = previous[1]
            changes = []
            for i, (step, value) in enumerate(sides):
                old_step, old_value = old_sides[i]
                if value and (step, value) != old_sides[i]:
                    changes.append(with_side(i, step, value) if step != old_step or not old_value else value)
            message = menu_text(NativeMenu(visible=tuple(changes)), expanded=True)
        if not message or not self.auto_menu or self._speak(message, now):
            self._spoken_selection = current

    def hotkeys(self, now: float, down: set[int], ctrl: bool = False, shift: bool = False) -> None:
        edges = down - self._pressed
        self.sync_keys(down)
        for key in sorted(edges):
            if key == F5 and not ctrl and not shift:
                self.cues.player = 1 - self.cues.player
                if self._combat is not None and self._combat[0] == 6:
                    self._clear_guest(now)
                message = f"Tracking player {self.cues.player + 1}."
            elif key == F6 and not ctrl and not shift:
                self.cues.beacon_on = not self.cues.beacon_on
                if not self.cues.beacon_on:
                    self.beacon.stop()
                message = "Distance beep on." if self.cues.beacon_on else "Distance beep off."
            elif key == F7 and ctrl and not shift:
                self.cues.health_on = not self.cues.health_on
                message = "Health announcements on." if self.cues.health_on else "Health announcements off."
            elif key == F7 and not ctrl and not shift:
                message = self.cues.status()
            elif key == F8 and ctrl and not shift:
                self.auto_menu = not self.auto_menu
                message = "Automatic menu speech on." if self.auto_menu else "Automatic menu speech off."
            elif key == F8 and not ctrl:
                view = self.menu or self._selection
                message = menu_text(view, shift) if view is not None else ""
                if (not message and self._combat is not None and self._combat[0] == 6
                        and self._guest_at is not None and now - self._guest_at <= 0.32):
                    if self._movement_prompt:
                        self._speak_movement(now, 1.0)
                        continue
                    message = "No movement prompt."
                message = message or "Screen information unavailable."
            elif key == F9 and not ctrl and not shift:
                self.cues.side_on = not self.cues.side_on
                message = "Side announcements on." if self.cues.side_on else "Side announcements off."
            else:
                continue
            self._speak(message, now, 1.0)


class GuestObserver:
    def __init__(self, process: ReadOnlyProcess) -> None:
        self.process = process
        self.sampler = Sampler(process)
        self.request: GuestRequest | None = None
        self.sample: GuestSample = None, 0.0, None
        self.stop_event = Event()
        self.thread = Thread(target=self._run, name="CollectionAccess combat reader", daemon=True)

    def start(self) -> None:
        self.thread.start()

    def close(self) -> None:
        self.stop_event.set()
        self.thread.join()

    def _run(self) -> None:
        identity = None
        reported: set[int] = set()
        try:
            while not self.stop_event.is_set():
                request = self.request
                if request is None or not self.process.is_foreground():
                    identity = None
                    self.sample = None, 0.0, None
                    self.stop_event.wait(0.04)
                    continue
                game, mode, generation, player = request
                if (game, mode, generation) != identity:
                    identity = game, mode, generation
                    self.sampler.reset(game)
                now = time.monotonic()
                view = self.sampler.read(now, player)
                self.sample = request, now, view
                if view is not None and view.phase not in ("select", "navigation") and game not in reported:
                    LOG.info("Received a live offline combat frame for title index %d.", game)
                    reported.add(game)
                self.stop_event.wait(0.025)
        except Exception as error:
            self.sample = None, 0.0, None
            LOG.error("Combat memory reader stopped (%s).", type(error).__name__)


def _poll(process: ReadOnlyProcess, reader: NativeMenuReader, speech: Speech, beacon: Beacon) -> None:
    controls = NativeControls(speech, beacon)
    guest = GuestObserver(process)
    guest.start()
    had_focus = False
    try:
        while True:
            in_foreground = process.is_foreground()
            if in_foreground:
                menu = reader.read()
            if not in_foreground or not process.is_foreground():
                if had_focus:
                    guest.request = None
                    controls.lose_focus(time.monotonic())
                had_focus = False
                time.sleep(0.025)
                continue
            now = time.monotonic()
            down = {key for key in range(F5, F9 + 1) if key_down(key)}
            if not had_focus:
                controls.sync_keys(down)
            had_focus = True
            controls.observe(menu, now)
            now = time.monotonic()
            controls.guest(guest.sample, now)
            controls.hotkeys(now, down, key_down(CONTROL), key_down(SHIFT))
            guest.request = controls.request
            if controls.cues.beep_due(now):
                beacon.pulse()
            time.sleep(0.012)
    finally:
        beacon.stop()
        guest.close()


def run() -> None:
    """Entry point used by the native loader's worker thread."""
    base = Path(__file__).resolve().parents[1]
    with ExitStack() as cleanup:
        handler = logging.FileHandler(base / "native-access.log", encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        cleanup.callback(handler.close)
        LOG.addHandler(handler)
        cleanup.callback(LOG.removeHandler, handler)
        cleanup.callback(LOG.setLevel, LOG.level)
        LOG.setLevel(logging.INFO)
        try:
            speech = Speech(base / "prism.dll")
            cleanup.callback(speech.close)
            executable = current_executable()
            supported = executable.name.casefold() == EXE.casefold()
            if supported:
                with executable.open("rb") as stream:
                    supported = file_digest(stream, "sha256").hexdigest() == IMAGE_HASH
            if not supported:
                LOG.error("Unsupported collection executable.")
                speech.say("This collection build is unsupported.")
                return
            process = ReadOnlyProcess.current()
            cleanup.callback(process.close)
            reader = NativeMenuReader(process, game_dir=executable.parent)
            LOG.info("Radar Clash 0.1.1 attached to Steam build 18370838. Reader revision 7. Prism backend %s.",
                     speech.backend_name or "unavailable")
            _poll(process, reader, speech, Beacon(base / "distance.wav"))
        except Exception as error:
            LOG.error("Native host stopped (%s).", type(error).__name__)
