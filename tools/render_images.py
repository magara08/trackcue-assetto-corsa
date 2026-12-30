"""Renders the pictures of the website and the README into docs/images.

The panels are drawn by the real app code, run outside the game by tests/harness.py on invented tracks, so they follow
the apps when these change. Only the background is drawn here. No game screenshots, no real circuits, no real laps.

    python tools/render_images.py            all images
    python tools/render_images.py hero       only the images whose name contains "hero"

Needs Microsoft Edge (or another Chromium browser through --browser) to turn SVG into PNG. It only opens local files.
"""
from __future__ import annotations

import argparse
import math
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Callable

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from harness import Driver, Game, Point, Track, stadium  # noqa: E402

OUT = ROOT / "docs" / "images"
FONT = "'Segoe UI', 'Helvetica Neue', Arial, sans-serif"
GROUND = "#4a5157"  # flat grey behind the single panels
INK, SOFT = "#f3f5f6", "#c3cacf"

Panel = tuple[str, float, float]  # SVG elements, width, height


# --------------------------------------------------------------------------- invented tracks and laps


def road(*parts: tuple[float, float]) -> list[Point]:
    """Points every 2 m. Each part is (length, 0) for a straight or (radius, degrees) for a bend, positive to the right."""
    x = z = heading = 0.0
    points = [(x, z)]
    for size, degrees in parts:
        length = size * math.radians(abs(degrees)) if degrees else size
        for _ in range(round(length / 2)):
            heading += math.copysign(2 / size, degrees) if degrees else 0
            # the game's X axis points to the left of its Z axis when seen from above, hence the sign the apps expect
            x, z = x - 2 * math.sin(heading), z + 2 * math.cos(heading)
            points.append((x, z))
    return points


SECTORS = ("Old Bridge", "Quarry", "Long Left", "Orchard", "Mill Hill", "Railway", "Chapel", "Pine Wood", "Reservoir",
           "Hairpin", "Stone Wall", "Crossroads", "Farm", "Last Climb")
BRAKING = (0.045, 0.13, 0.2, 0.29, 0.36, 0.45, 0.52, 0.61, 0.69, 0.76, 0.85, 0.94)  # where each invented braking starts
BRAKE_LENGTH = 0.012  # of the lap


def pedals(s: float) -> tuple[float, float]:
    return (0.0, 0.8) if any(b <= s < b + BRAKE_LENGTH for b in BRAKING) else (1.0, 0.0)


def speed(pace: Callable[[float], float]) -> Callable[[float], float]:
    """Speed trace of a lap: drops over each braking zone, builds up again after it. `pace(s)` scales it."""

    def at(s: float) -> float:
        since = min((s - b) % 1 for b in BRAKING)
        if since < BRAKE_LENGTH:
            v = 215 - 125 * since / BRAKE_LENGTH
        else:
            v = 215 - 125 * math.exp(-(since - BRAKE_LENGTH) / 0.022)
        return v * pace(s)

    return at


class DeltaRun:
    """TrackCue Delta with one invented reference lap behind it and another lap in progress."""

    def __init__(self, folder: Path):
        track = Track(stadium(3300, 60))
        self.game = Game("TrackCueDelta", folder, track, sector_name=lambda s: SECTORS[min(13, int(s % 1 * 14))])
        self.driver = Driver(self.game, speed(lambda s: 1 + 0.012 * math.sin(s * 40)), pedals=pedals)
        self.driver.lap(2)
        # better in some places and worse in others, a little faster overall
        self.driver.speed = speed(lambda s: 1.004 + 0.022 * math.sin(s * 19 + 0.4))
        self.pace = self.driver.speed

    def until(self, wanted: Callable[[list[str]], bool]) -> "DeltaRun":
        for _ in range(60 * 600):
            if wanted(self.texts()):
                return self
            self.driver.step()
        raise SystemExit("the invented lap never reached the state wanted for a picture")

    def texts(self) -> list[str]:
        return self.game.draw("windowDelta", 420, 104)

    def panel(self, window: str = "windowDelta", w: float = 420, h: float = 104) -> Panel:
        self.game.draw(window, w, h)
        return self.game.svg(), w, h


def delta_of(texts: list[str]) -> float:
    """The big number of the delta window, 0 while there is none."""
    try:
        return float(texts[1])
    except ValueError:
        return 0.0


def brake_fill(run: DeltaRun) -> float:
    """How full the braking cue is, from 0 to 1 (0 when hidden)."""
    svg = run.panel("windowBrake", 420, 22)[0]
    return float(svg.splitlines()[2].split('width="')[1].split('"')[0]) / 410 if svg else 0.0


def note(folder: Path, *parts: tuple[float, float], start: float = 0, wanted: str, kmh: float = 110) -> Panel:
    """TrackCue Notes on an invented road, driven until its panel shows the text wanted."""
    track = Track(road(*parts), closed=False)
    game = Game("TrackCueNotes", folder, track)
    for metre in range(int(start), int(track.length)):
        s = metre / track.length
        game.place(s)
        game.frame(1 / 60, splinePosition=s, speedKmh=kmh)
        if wanted in game.draw("windowNotes", 220, 100):
            return game.svg(), 220, 100
    raise SystemExit(f"no note shows {wanted}")


# --------------------------------------------------------------------------- composition


def put(panel: Panel, x: float, y: float, scale: float) -> str:
    return f'<g transform="translate({x:g} {y:g}) scale({scale:g})">{panel[0]}</g>'


def svg(w: float, h: float, *body: str) -> str:
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w:g} {h:g}" width="{w:g}" height="{h:g}" '
            f'font-family="{FONT}" style="display:block">{"".join(body)}</svg>')


def text(s: str, x: float, y: float, size: float, fill: str = INK, weight: int = 600, anchor: str = "start") -> str:
    return f'<text x="{x:g}" y="{y:g}" font-size="{size:g}" font-weight="{weight}" fill="{fill}" text-anchor="{anchor}">{s}</text>'


def single(panel: Panel, pad: float = 28, scale: float = 2) -> str:
    w, h = round(panel[1] * scale + 2 * pad), round(panel[2] * scale + 2 * pad)
    return svg(w, h, f'<rect width="{w:g}" height="{h:g}" fill="{GROUND}"/>', put(panel, pad, pad, scale))


def scene(w: float, h: float, horizon: float, centre: float, focal: float) -> str:
    """A made-up country road bending right, in flat greys: something for the translucent panels to sit on."""
    eye, half, start, radius = 1.9, 3.6, 24.0, 62.0  # metres: eye height, half road width, where the bend starts, its radius

    def spot(d: float, side: float) -> tuple[float, float] | None:
        a = max(0.0, d - start) / radius
        x = radius * (1 - math.cos(a)) + side * math.cos(a)
        z = min(d, start) + radius * math.sin(a) - side * math.sin(a)
        return (centre + focal * x / z, horizon + focal * eye / z) if z > 1 else None

    def strip(a: float, b: float, fill: str, d0: float = 2.0, d1: float = 108.0) -> str:
        n = max(2, int((d1 - d0) / 0.75))
        ds = [d0 + (d1 - d0) * i / n for i in range(n + 1)]
        pts = [p for p in (spot(d, a) for d in ds) if p] + [p for p in (spot(d, b) for d in reversed(ds)) if p]
        return f'<polygon points="{" ".join(f"{x:.1f},{y:.1f}" for x, y in pts)}" fill="{fill}"/>'

    def ridge(base: float, height: float, wave: float, shift: float, fill: str) -> str:
        n = 80
        pts = [(w * i / n, base - height * (0.55 + 0.3 * math.sin(i / n * wave + shift) + 0.15 * math.sin(i / n * wave * 2.7 + shift * 2)))
               for i in range(n + 1)]
        return f'<polygon points="0,{base:g} {" ".join(f"{x:.1f},{y:.1f}" for x, y in pts)} {w:g},{base:g}" fill="{fill}"/>'

    dashes = "".join(strip(-0.09, 0.09, "#c9ced1", d, d + 3) for d in range(3, 80, 9))
    return "".join((
        f'<rect width="{w:g}" height="{h:g}" fill="#a3abb0"/>',
        ridge(horizon + 2, h * 0.24, 7, 0.6, "#919a9f"),
        ridge(horizon + 2, h * 0.12, 11, 2.4, "#7c868b"),
        f'<rect y="{horizon:g}" width="{w:g}" height="{h - horizon:g}" fill="#666f73"/>',
        strip(-half - 1.3, half + 1.3, "#747d81"),
        strip(-half, half, "#41474c"),
        strip(-half + 0.2, -half + 0.38, "#c9ced1"),
        strip(half - 0.38, half - 0.2, "#c9ced1"),
        dashes,
    ))


FAVICON = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect width="64" height="64" rx="13" fill="#14181b"/>'
           '<rect x="7" y="25" width="50" height="14" rx="7" fill="#3a4146"/><path d="M36 25H14a7 7 0 0 0 0 14h22z" fill="#52e07a"/>'
           '<rect x="34" y="14" width="5" height="36" rx="1.5" fill="#fff"/></svg>\n')


def pictures(tmp: Path) -> dict[str, tuple[str, float]]:
    """Every image as SVG, with the pixel density of its PNG."""

    def folder(name: str) -> Path:
        d = tmp / name
        d.mkdir()
        return d

    run = DeltaRun(folder("delta"))
    quiet = lambda t: "BEST" in t  # noqa: E731 - the bottom line shows the records, not a sector result
    run.until(lambda t: quiet(t) and delta_of(t) < -0.25 and 0.62 < brake_fill(run) < 0.8)
    ahead, brake = run.panel(), run.panel("windowBrake", 420, 22)
    brakes = []
    for low, high in ((0.3, 0.45), (0.7, 0.9)):
        run.until(lambda t: low < brake_fill(run) < high)
        brakes.append(run.panel("windowBrake", 420, 22))
    # past the braking point without braking, the cue stays red
    run.driver.pedals = lambda s: (1.0, 0.0)
    run.driver.speed = lambda s: 212
    run.until(lambda t: 'width="410.0"' in run.panel("windowBrake", 420, 22)[0].splitlines()[-1:][0]
              if run.panel("windowBrake", 420, 22)[0] else False)
    brakes.append(run.panel("windowBrake", 420, 22))
    run.driver.pedals, run.driver.speed = pedals, run.pace

    lap = DeltaRun(folder("lap"))
    states = [("Ahead of your best lap", lap.until(lambda t: quiet(t) and delta_of(t) < -0.3).panel())]
    states.append(("A sector has just ended", lap.until(lambda t: not quiet(t) and len(t) > 5 and t[-1].startswith("-") and len(t[-1]) > 2).panel()))
    lap.driver.speed = speed(lambda s: 0.965)
    states.append(("Behind", lap.until(lambda t: quiet(t) and delta_of(t) > 0.4).panel()))
    lap.driver.speed = speed(lambda s: 1.013)
    states.append(("New best lap", lap.until(lambda t: "LAST LAP" in t and delta_of(t) < 0).panel()))

    table = DeltaRun(folder("table"))
    table.driver.lap(1)
    table.driver.speed = lambda s: 0.0
    table.driver.wait(2)
    sectors = table.panel("windowSectors", 300, 374)

    linked = ((160, 0), (78, 58), (14, 0), (46, -75), (120, 0))
    corner = note(folder("note"), *linked, start=60, wanted="60 m")
    bends = ((19, 160), (32, -115), (52, 90), (80, -65), (128, 48), (230, -32))
    scale = [note(folder(f"bend{i}"), (200, 0), b, (150, 0), start=60, wanted="80 m") for i, b in enumerate(bends)]

    out: dict[str, tuple[str, float]] = {}

    w, h = 1600, 640
    out["hero"] = svg(w, h, scene(w, h, 384, 800, 700), put(ahead, 465, 44, 1.6), put(brake, 465, 224, 1.6),
                      put(corner, 1161, 44, 1.6)), 1
    w, h = 780, 760
    out["hero-phone"] = svg(w, h, scene(w, h, 500, 330, 560), put(ahead, 34, 36, 1.695), put(brake, 34, 222, 1.695),
                            put(corner, 220, 282, 1.545)), 1

    out["delta"] = single(ahead), 1
    out["brake-cue"] = single(stack(brakes, 16)), 1
    out["sectors"] = single(sectors), 1
    out["notes"] = single(corner, scale=3), 1

    gap, pad, head = 28, 28, 30
    cell_w, cell_h = 420, 104 + head
    body = []
    for i, (label, panel) in enumerate(states):
        y = pad + i * (cell_h + gap)
        body += [text(label, pad + 2, y + 18, 18), put(panel, pad, y + head, 1)]
    w, h = cell_w + 2 * pad, 2 * pad + len(states) * cell_h + (len(states) - 1) * gap
    out["delta-states"] = svg(w, h, f'<rect width="{w}" height="{h}" fill="{GROUND}"/>', *body), 2

    pad, gap = 28, 20
    w, h = 3 * 220 + 2 * gap + 2 * pad, 2 * 100 + gap + 2 * pad
    out["severity"] = svg(w, h, f'<rect width="{w}" height="{h}" fill="{GROUND}"/>', *(
        put(p, pad + i % 3 * (220 + gap), pad + i // 3 * (100 + gap), 1) for i, p in enumerate(scale))), 2

    # link preview: exactly 1280 x 640, with the important things away from the edges
    w, h = 1280, 640
    out["social-preview"] = svg(w, h, scene(w, h, 330, 800, 620), f'<rect y="404" width="{w}" height="236" fill="#14181b"/>',
                                put(ahead, 80, 72, 1.6), put(brake, 80, 252, 1.6), put(corner, 814, 72, 1.75),
                                text("TrackCue", 80, 498, 76, weight=700),
                                text("Live delta and pace notes for Assetto Corsa", 83, 560, 40, SOFT),
                                text("Free and open source. Needs Custom Shaders Patch.", 83, 604, 26, "#9aa4aa", 400)), 1

    out["icon-180"] = FAVICON.replace("<svg ", '<svg width="180" height="180" style="display:block" ').replace('rx="13"', ""), 1
    return out


def stack(panels: list[Panel], gap: float) -> Panel:
    y, body = 0.0, []
    for p in panels:
        body.append(put(p, 0, y, 1))
        y += p[2] + gap
    return "".join(body), panels[0][1], y - gap


# --------------------------------------------------------------------------- PNG


def find_browser() -> str | None:
    for base in (r"C:\Program Files (x86)", r"C:\Program Files"):
        p = Path(base) / "Microsoft" / "Edge" / "Application" / "msedge.exe"
        if p.is_file():
            return str(p)
    return shutil.which("msedge") or shutil.which("microsoft-edge") or shutil.which("chromium")


def to_png(browser: str, picture: str, density: float, target: Path, tmp: Path) -> None:
    w, h = (float(picture.split(f'{k}="', 1)[1].split('"')[0]) for k in ("width", "height"))
    page = tmp / f"{target.stem}.html"
    page.write_text(f'<!DOCTYPE html><meta charset="utf-8"><style>html,body{{margin:0;overflow:hidden}}</style>{picture}', "utf-8")
    subprocess.run([browser, "--headless=new", "--disable-gpu", "--no-first-run", "--disable-extensions", "--hide-scrollbars",
                    f"--user-data-dir={tmp / 'browser'}", f"--force-device-scale-factor={density:g}",
                    f"--window-size={math.ceil(w)},{math.ceil(h)}", f"--screenshot={target}", page.as_uri()],
                   check=True, capture_output=True, timeout=60)
    if not target.is_file():
        raise SystemExit(f"the browser did not write {target.name}")


def main() -> None:
    cli = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    cli.add_argument("only", nargs="?", default="", help="part of the name of the images to render")
    cli.add_argument("--browser", default=find_browser(), help="Edge or Chromium executable")
    args = cli.parse_args()
    if not args.browser:
        raise SystemExit("Microsoft Edge not found, use --browser")
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "favicon.svg").write_text(FAVICON, "utf-8", newline="\n")
    tmp = Path(tempfile.mkdtemp(prefix="trackcue-images-"))
    try:
        for name, (picture, density) in pictures(tmp).items():
            if args.only in name:
                target = OUT / f"{name}.png"
                to_png(args.browser, picture, density, target, tmp)
                print(f"{target.relative_to(ROOT).as_posix()}  {target.stat().st_size / 1024:.0f} KB")
    finally:
        # the browser keeps files of its profile open for a moment after it ends
        for _ in range(20):
            shutil.rmtree(tmp, ignore_errors=True)
            if not tmp.exists():
                break
            time.sleep(0.25)


if __name__ == "__main__":
    main()
