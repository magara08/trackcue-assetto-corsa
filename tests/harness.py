"""Runs the real app code outside the game: LuaJIT, a mocked CSP API and synthetic tracks.

Nothing here needs Assetto Corsa, installed tracks or recorded laps.
"""
from __future__ import annotations

import bisect
import math
from pathlib import Path
from typing import Callable

import lupa.luajit21 as luajit

ROOT = Path(__file__).resolve().parents[1]
APPS = ROOT / "apps" / "lua"
Point = tuple[float, float]


# --------------------------------------------------------------------------- tracks


def stadium(straight: float = 400, radius: float = 50, step: float = 4, mirrored: bool = False) -> list[Point]:
    """Closed track: two straights joined by two half circles. Starts halfway along a straight."""
    pts: list[Point] = []
    half = straight / 2
    arc = math.pi * radius
    total = 2 * straight + 2 * arc
    n = round(total / step)
    for i in range(n):
        d = i * total / n
        if d < half:
            x, z = 0.0, d
        elif d < half + arc:
            a = (d - half) / radius
            x, z = radius - radius * math.cos(a), half + radius * math.sin(a)
        elif d < half + arc + straight:
            x, z = 2 * radius, half - (d - half - arc)
        elif d < half + 2 * arc + straight:
            a = (d - half - arc - straight) / radius
            x, z = radius + radius * math.cos(a), -half - radius * math.sin(a)
        else:
            x, z = 0.0, -half + (d - half - 2 * arc - straight)
        pts.append((-x if mirrored else x, z))
    return pts


class Track:
    """A line sampled by distance, with the same lookups the game offers."""

    def __init__(self, points: list[Point], closed: bool = True):
        self.points, self.closed = points, closed
        line = points + points[:1] if closed else points
        self._line, self._d = line, [0.0]
        for a, b in zip(line, line[1:]):
            self._d.append(self._d[-1] + math.dist(a, b))
        self.length = self._d[-1]

    def at(self, s: float) -> Point:
        d = (s % 1 if self.closed else min(1, max(0, s))) * self.length
        i = max(1, min(len(self._d) - 1, bisect.bisect(self._d, d)))
        a, b = self._line[i - 1], self._line[i]
        w = (d - self._d[i - 1]) / max(1e-9, self._d[i] - self._d[i - 1])
        return a[0] + (b[0] - a[0]) * w, a[1] + (b[1] - a[1]) * w


# --------------------------------------------------------------------------- game


class Game:
    """One app loaded in one session of the fake game."""

    def __init__(self, app: str, docs: Path, track: Track | None = None, *, car: str = "test_car",
                 track_id: str = "test_track", layout: str = "", length: float | None = None,
                 sector_name: Callable[[float], str] = lambda s: ""):
        self.docs, self.track = Path(docs), track
        self.unreadable: set[str] = set()  # file names that exist but cannot be read (open in another program)
        self.unwritable: set[str] = set()  # file names that cannot be written or replaced
        self.read_only = False  # no writes at all
        self.lua = luajit.LuaRuntime(unpack_returned_tuples=True)
        g = self.g = self.lua.globals()
        py = g.PY = self.lua.table()
        py.docs = self.docs.as_posix()
        py.car, py.track, py.layout, py.spline = car, track_id, layout, track is not None
        py.at = track.at if track else (lambda s: (0.0, 0.0))
        py.sector_name = sector_name
        py.can_load = True
        py.load, py.save, py.exists, py.mkdir = self._load, self._save, self._exists, self._mkdir
        py["delete"], py.move = self._delete, self._move
        self.lua.execute((ROOT / "tests" / "mock.lua").read_text("utf-8"))
        g.sim.trackLengthM = length if length is not None else (track.length if track else 0)
        folder = (APPS / app).as_posix()
        self.lua.execute(f"package.path = [[{folder}/?.lua]]")
        self.lua.execute((APPS / app / f"{app}.lua").read_text("utf-8"), name=f"@{app}.lua")

    # files, as the game sees them
    def _load(self, f):
        p = Path(f)
        if p.name in self.unreadable or not p.is_file():
            return None
        return p.read_bytes().decode("utf-8", "surrogateescape")

    def _save(self, f, data, ensure):
        assert ensure is True, "io.save without 'ensure' can leave half a file"
        p = Path(f)
        if self.read_only or p.name in self.unwritable or not p.parent.is_dir():
            return False
        p.write_bytes((data or "").encode("utf-8", "surrogateescape"))
        return True

    def _exists(self, f):
        return Path(f).is_file()

    def _mkdir(self, d):
        if self.read_only or Path(d).is_dir():
            return False
        Path(d).mkdir(parents=True)
        return True

    def _delete(self, f):
        p = Path(f)
        if self.read_only or p.name in self.unwritable or not p.is_file():
            return False
        p.unlink()
        return True

    def _move(self, a, b, replace):
        a, b = Path(a), Path(b)
        if self.read_only or a.name in self.unwritable or b.name in self.unwritable or not a.is_file() or (b.exists() and not replace):
            return False
        a.replace(b)
        return True

    # screen
    def draw(self, window: str, w: float, h: float) -> list[str]:
        """Calls script.<window>() and returns every text drawn."""
        self.g.begin(w, h)
        self.g.script[window]()
        return list(self.g.TEXTS.values())

    def svg(self) -> str:
        """SVG elements of the last draw()."""
        return "\n".join(self.g.SHAPES.values())

    def labels(self, window: str = "windowSettings") -> list[str]:
        """Every label of a settings window."""
        self.g.begin(400, 400)
        self.g.script[window]()
        return list(self.g.LABELS.values())

    def press(self, button: str) -> None:
        self.g.BUTTONS[button]()

    # time
    def frame(self, dt: float, **car) -> None:
        """Advances one frame after setting the given car fields."""
        for k, v in car.items():
            self.g.car[k] = v
        self.g.NOW += dt
        self.g.script.update(dt)

    def place(self, s: float) -> None:
        """Puts the car on the track line at position s, facing forward."""
        if not self.track:
            return
        x, z = self.track.at(s)
        x2, z2 = self.track.at(s + 2 / self.track.length)
        n = math.dist((x, z), (x2, z2)) or 1
        p, l = self.g.car.position, self.g.car.look
        p.x, p.z, l.x, l.z = x, z, (x2 - x) / n, (z2 - z) / n


class Driver:
    """Drives a closed track the way the game reports it: position, lap clock, lap count and lap events.

    `speed(s)` gives km/h at a position. `pedals(s)` optionally gives (gas, brake).
    """

    def __init__(self, game: Game, speed: Callable[[float], float] | float, *, fps: float = 60, start: float = 0.9,
                 pedals: Callable[[float], tuple[float, float]] = lambda s: (1.0, 0.0)):
        self.g, self.fps, self.s, self.pedals = game, fps, start, pedals
        self.speed = speed if callable(speed) else (lambda s: speed)
        self.clock = 0.0  # seconds on the game's lap clock
        self.laps = 0
        self.valid, self.cuts = True, 0  # what the game will say about the lap in progress
        self.length = game.g.sim.trackLengthM
        self.finished: list[float] = []  # lap times reported by the game, in seconds

    def step(self) -> None:
        dt = 1 / self.fps
        v = self.speed(self.s)
        ds = v / 3.6 * dt / self.length
        c = self.g.g.car
        done = None
        if self.s + ds >= 1:
            before = (1 - self.s) / ds * dt
            done = round((self.clock + before) * 1000)
            self.s, self.clock = self.s + ds - 1, dt - before
            self.laps += 1
            c.previousLapTimeMs, c.lapCount = done, self.laps
            c.isLastLapValid, c.lastLapCutsCount = self.valid, self.cuts
        else:
            self.s, self.clock = self.s + ds, self.clock + dt
        gas, brake = self.pedals(self.s)
        self.g.place(self.s)
        c.splinePosition, c.lapTimeMs = self.s, round(self.clock * 1000)
        if done is not None:
            self.finished.append(done / 1000)
            self.g.g.fire("lapCompleted", 0, done, self.valid, self.cuts, self.laps)
            self.valid, self.cuts = True, 0
        self.g.frame(dt, splinePosition=self.s, lapTimeMs=round(self.clock * 1000), speedKmh=v, gas=gas, brake=brake)

    def to(self, s: float) -> None:
        """Drives forward until position s, crossing the line if needed."""
        crossed = self.s < s
        laps = self.laps
        for _ in range(2_000_000):
            if (crossed or self.laps > laps) and self.s >= s:
                return
            self.step()
        raise AssertionError("never got there")

    def lap(self, n: int = 1) -> None:
        """Drives until the line has been crossed n more times, plus two seconds so the app can save the lap."""
        goal = self.laps + n
        while self.laps < goal:
            self.step()
        self.wait(2)

    def wait(self, seconds: float) -> None:
        for _ in range(round(seconds * self.fps)):
            self.step()

    def teleport(self, s: float, *, clock: float | None = 0.0, event: str | None = "carJumped") -> None:
        """Moves the car elsewhere. `clock` is the lap clock afterwards (None keeps it running)."""
        self.s = s
        if clock is not None:
            self.clock = clock
        c = self.g.g.car
        c.resetCounter += 1
        if event == "carJumped":
            self.g.g.fire("carJumped", 0)
        elif event == "sessionStart":
            self.laps = c.lapCount = 0
            c.previousLapTimeMs = 0
            self.g.g.fire("sessionStart", 0, True)

    def restart(self, s: float) -> None:
        """Restarts the session. As measured in the game: both events come while the car still shows the old
        position and lap clock, the cuts of the last lap are already forgotten, and one frame later all is new."""
        c = self.g.g.car
        c.resetCounter += 1
        c.lastLapCutsCount = 0
        self.g.g.fire("sessionStart", 0, True)
        self.g.g.fire("carJumped", 0)
        self.g.frame(1 / self.fps)
        self.s, self.clock, self.laps = s, 0.0, 0
        c.lapCount = c.previousLapTimeMs = 0
        self.valid, self.cuts = True, 0

    def load_state(self, s: float) -> None:
        """Loads a saved car state: the lap clock keeps running and the event comes twice, in this frame and the next."""
        self.s = s
        self.g.g.car.splinePosition = s
        self.g.place(s)
        self.g.g.fire("carJumped", 0)
        self.step()
        self.g.g.fire("carJumped", 0)
        self.step()


class OpenDriver(Driver):
    """Drives a layout whose clock starts at `begin` and stops at `end`; elsewhere the lap clock stays at 0."""

    def __init__(self, game: Game, speed: Callable[[float], float] | float, *, begin: float, end: float, **kwargs):
        super().__init__(game, speed, **{"start": begin - 0.05, **kwargs})
        self.begin, self.end, self.timing = begin, end, False

    def step(self) -> None:
        dt = 1 / self.fps
        v = self.speed(self.s)
        ds = v / 3.6 * dt / self.length
        c = self.g.g.car
        old, new, done = self.s, self.s + ds, None
        if self.timing:
            self.clock += dt
            if old < self.end <= new:
                done = round((self.clock - (new - self.end) / ds * dt) * 1000)
                self.timing, self.clock, self.laps = False, 0.0, self.laps + 1
                c.previousLapTimeMs, c.lapCount = done, self.laps
                c.isLastLapValid, c.lastLapCutsCount = self.valid, self.cuts
        elif old < self.begin <= new:
            self.timing, self.clock = True, (new - self.begin) / ds * dt
        self.s = new % 1
        gas, brake = self.pedals(self.s)
        self.g.place(self.s)
        c.splinePosition, c.lapTimeMs = self.s, round(self.clock * 1000)
        if done is not None:
            self.finished.append(done / 1000)
            self.g.g.fire("lapCompleted", 0, done, self.valid, self.cuts, self.laps)
            self.valid, self.cuts = True, 0
        self.g.frame(dt, speedKmh=v, gas=gas, brake=brake)
