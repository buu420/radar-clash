from array import array
from dataclasses import dataclass
from math import ceil, cos, isfinite, sin

SAMPLE_RATE = 44100
BEACON_FRAMES = 3528


def beacon_pcm() -> bytes:
    """Center-panned reference cue from Fighting Chance, Z Sense and Echo Stone."""
    pcm = array("h")
    theta = 3.141590118408203 * 0.25
    for sample in range(BEACON_FRAMES):
        progress = sample / BEACON_FRAMES
        envelope = min(1.0, progress * 10.0, (1.0 - progress) * 10.0)
        level = sin(sample / SAMPLE_RATE * 5026.5439453125) * envelope * 0.4 * 32000.0
        pcm.extend((int(level * cos(theta)), int(level * sin(theta))))
    return pcm.tobytes()


def beep_interval(gap: float, reference: float) -> float:
    """Repeat faster as the gap closes against the opening spacing."""
    return 0.150 + 1.350 * max(0.0, min(1.0, gap / (2.0 * reference)))


@dataclass(frozen=True, slots=True)
class BattleView:
    key: tuple[int, ...]
    x: tuple[float, float] | None
    health: tuple[int | None, int | None]
    meter: tuple[float | None, float | None]
    meter_label: str
    label: tuple[str, str]
    extra: str = ""
    enemy_target: bool = False


class CueState:
    def __init__(self) -> None:
        self.player = 0
        self.beacon_on = True
        self.health_on = True
        self.side_on = True
        self.view: BattleView | None = None
        self._key: tuple[int, ...] | None = None
        self._reference: float | None = None
        self._last_beep: float | None = None
        self._at = float("-inf")
        self._side = ""
        self._side_candidate = ""
        self._side_count = 0
        self._tracked = self.player
        self._said_side = ""
        self._health_baseline: list[tuple[str, int | None]] = []
        self._meter_baseline: float | None = None

    def _positions(self, view: BattleView) -> tuple[float, float] | None:
        if view.x is None or not all(isfinite(value) for value in view.x):
            return None
        index = 0 if view.enemy_target else self.player
        return view.x[index], view.x[1 - index]

    def _observed_side(self, view: BattleView) -> str:
        positions = self._positions(view)
        if positions is None or abs(positions[1] - positions[0]) < 2.0:
            return ""
        if view.enemy_target:
            return "right" if positions[0] < positions[1] else "left"
        return "left" if positions[0] < positions[1] else "right"

    def update(self, view: BattleView | None, now: float, allow_speech: bool = True) -> tuple[str, ...]:
        previous = self.view
        self.view = view
        self._at = now
        if view is None:
            self._side = self._side_candidate = ""
            self._side_count = 0
            self._last_beep = None
            return ()

        if view.key != self._key:
            previous = None
            self._key = view.key
            self._reference = None
            self._last_beep = None
        positions = self._positions(view)
        if positions is None:
            self._last_beep = None
        if self._reference is None and positions is not None:
            self._reference = max(abs(positions[0] - positions[1]), 12.0)

        messages: list[str] = []
        side = self._observed_side(view)
        if previous is not None and self._tracked != self.player:
            self._side = self._said_side = self._observed_side(previous)
            self._side_candidate = ""
            self._side_count = 0
            self._tracked = self.player
            self._meter_baseline = previous.meter[self.player]
        if previous is None:
            self._side = self._said_side = side
            self._side_candidate = ""
            self._side_count = 0
            self._tracked = self.player
            self._health_baseline = list(zip(view.label, view.health))
            self._meter_baseline = view.meter[self.player]
            return ()

        if side and side != self._side:
            if side != self._side_candidate:
                self._side_candidate = side
                self._side_count = 0
            self._side_count += 1
            if self._side_count >= 2:
                self._side = side
        else:
            self._side_candidate = ""
            self._side_count = 0

        if side and side == self._side and side != self._said_side:
            if not self.side_on:
                self._said_side = side
            elif allow_speech:
                self._said_side = side
                messages.append(f"Enemy to your {side}." if view.enemy_target else f"You are on the {side}.")

        for i, (name, value) in enumerate(zip(view.label, view.health)):
            last_name, last_value = self._health_baseline[i]
            if not self.health_on or value is None or not name:
                self._health_baseline[i] = (name, value)
            elif name != last_name:
                if allow_speech:
                    self._health_baseline[i] = (name, value)
                    who = "Enemy" if view.enemy_target and i == 1 else f"Player {i + 1}"
                    messages.append(f"{who}. {name}. Health {value} percent.")
            elif last_value is None or value > last_value:
                self._health_baseline[i] = (name, value)
            elif ceil(value / 10) < ceil(last_value / 10) and allow_speech:
                self._health_baseline[i] = (name, value)
                messages.append(f"{name} health {value} percent.")

        meter = view.meter[self.player]
        old_meter = self._meter_baseline
        if meter is None or old_meter is None:
            self._meter_baseline = meter
        elif int(meter) != int(old_meter) and allow_speech:
            self._meter_baseline = meter
            messages.append(f"{view.meter_label.capitalize()} level {int(meter)}.")
        return tuple(messages)

    def beep_due(self, now: float) -> bool:
        if not self.beacon_on or self.view is None or now - self._at > 0.30:
            self._last_beep = None
            return False
        positions = self._positions(self.view)
        if positions is None or self._reference is None:
            return False
        interval = beep_interval(abs(positions[0] - positions[1]), self._reference)
        if self._last_beep is not None and now - self._last_beep < interval:
            return False
        self._last_beep = now
        return True

    def status(self) -> str:
        if self.view is None:
            return "Combat information unavailable."
        view = self.view
        parts = [f"{name} health {value} percent." for name, value in zip(view.label, view.health)
                 if name and value is not None]
        side = self._observed_side(view)
        if side:
            parts.append(f"Enemy to your {side}." if view.enemy_target else f"You are on the {side}.")
        meter = view.meter[self.player]
        if meter is not None:
            parts.append(f"{view.meter_label.capitalize()} {meter:g}.")
        if view.extra:
            parts.append(view.extra)
        return " ".join(parts) or "Combat information unavailable."
