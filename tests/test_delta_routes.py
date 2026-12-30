"""TrackCue Delta on road networks: one timer and one folder per route. The routes here are invented."""
import math

import pytest

from harness import Game, Track, stadium
from test_delta_timing import delta_texts

RING = stadium(straight=600, radius=100, step=10)  # closed, about 1.8 km
ROAD = [(2000.0, 10.0 * i) for i in range(161)]  # open, 1.6 km


def route_file(ring: str = "Ring", road: str = "Road", default: str | None = None) -> str:
    nodes = [*RING, RING[0], *ROAD]
    ring_length, n = Track(RING).length, len(RING) + 1
    lines = ["SRP1", *(f"{x:.2f};0;{z:.2f}" for x, z in nodes)]
    lines += [f"R;{ring};1;1;{ring_length:.0f};1-{n}", *(f"S;Ring {k};{ring_length * k / 3:.1f}" for k in (1, 2, 3))]
    lines += [f"R;{road};0;1;1600;{n + 1}-{n + len(ROAD)}", "S;First;800", "S;Second;1600"]
    return "\n".join(lines + [f"D;{default}"] * bool(default)) + "\n"


def play(tmp_path, text: str, **kwargs) -> Game:
    folder = tmp_path / "TrackCueDelta/routes"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "test_net.csv").write_text(text, "utf-8", newline="\n")
    return Game("TrackCueDelta", tmp_path, track_id="test_net", **kwargs)


def go(game: Game, points: list, kmh: float, metres: float, start: float = 0, dt: float = 1 / 50, closed: bool = True) -> None:
    line = Track(points, closed)
    for i in range(round(metres / (kmh / 3.6 * dt))):
        d = start + i * kmh / 3.6 * dt
        (x, z), (x2, z2) = line.at(d / line.length), line.at((d + 1) / line.length)
        n = math.dist((x, z), (x2, z2)) or 1
        p, l = game.g.car.position, game.g.car.look
        p.x, p.z, l.x, l.z = x, z, (x2 - x) / n, (z2 - z) / n
        game.frame(dt, speedKmh=kmh, gas=1)


def folder(tmp_path, name: str):
    return tmp_path / f"TrackCueDelta/test_car__test_net__{name}"


def laps(tmp_path, name: str) -> list[float]:
    file = folder(tmp_path, name) / "history.csv"
    return [float(r.split(";")[1]) for r in file.read_text("utf-8").splitlines()[1:]] if file.is_file() else []


def test_laps_of_closed_and_open_routes(tmp_path):
    game = play(tmp_path, route_file())
    length = Track(RING).length
    go(game, RING, 180, length * 3.5)
    assert laps(tmp_path, "ring") == pytest.approx([length / 50] * 2, abs=0.02)  # the first one was joined halfway
    assert game.g.STORE["trackcue.route"] == "Ring"
    game.g.fire("carJumped", 0)
    go(game, ROAD, 180, 1590, closed=False)
    # the clock runs from 250 m after the beginning until 150 m before the end
    assert laps(tmp_path, "road") == pytest.approx([1200 / 50], abs=0.02)
    assert game.g.STORE["trackcue.route"] == "Road"


def test_most_driven_route_is_on_screen_first(tmp_path):
    game = play(tmp_path, route_file())
    go(game, ROAD, 180, 1590, closed=False)
    game = play(tmp_path, route_file())
    assert game.g.STORE["trackcue.route"] == "Road"
    texts = delta_texts(game)
    assert texts[texts.index("BEST") + 1] == "0:24.000"


def test_short_jump_on_a_route_starts_over(tmp_path):
    game = play(tmp_path, route_file())
    length = Track(RING).length
    go(game, RING, 180, length * 1.5)
    game.g.fire("carJumped", 0)
    go(game, RING, 180, length * 0.8, start=length * 0.5 + 60)
    assert laps(tmp_path, "ring") == []


def test_existing_latin_folder_names_do_not_change(tmp_path):
    game = play(tmp_path, route_file("C1 Inner (short)", "Grüner Weg – Süd"))
    go(game, ROAD, 180, 1590, closed=False)
    names = sorted(p.name for p in (tmp_path / "TrackCueDelta").iterdir())
    assert names == ["routes", "test_car__test_net__gr_ner_weg_s_d"]


def test_folder_names_of_routes_are_distinct(tmp_path):
    game = play(tmp_path, route_file())
    names = ["Ring", "C1 Inner", "C1-Inner", "湾岸線", "環状線", "湾岸線 1", "環状線 1", "Ünter", "Änter", "Кольцо", "Дорога", "C1 Inner"]
    folder_of = game.lua.eval("(function() local taken = {} return function(n) return require('storage').routeFolder(n, taken) end end)()")
    folders = [folder_of(n) for n in names]
    assert len(set(folders)) == len(names)
    assert folders[:2] == ["ring", "c1_inner"] and folders[7] == "_nter"
    assert all(set(f) <= set("abcdefghijklmnopqrstuvwxyz0123456789_") for f in folders)
    again = game.lua.eval("(function() local taken = {} return function(n) return require('storage').routeFolder(n, taken) end end)()")
    assert [again(n) for n in names] == folders


def test_non_latin_route_keeps_its_laps(tmp_path):
    text = route_file("Ring", "湾岸線")
    go(play(tmp_path, text), ROAD, 180, 1590, closed=False)
    texts = delta_texts(play(tmp_path, text))
    assert texts[texts.index("BEST") + 1] == "0:24.000"


def test_two_non_latin_routes_do_not_share_a_folder(tmp_path):
    names = "\u74b0\u72b6\u7dda", "\u6e7e\u5cb8\u7dda"
    game = play(tmp_path, route_file(*names))
    go(game, RING, 180, Track(RING).length * 2.5)
    game.g.fire("carJumped", 0)
    go(game, ROAD, 180, 1590, closed=False)
    folders = [p for p in (tmp_path / "TrackCueDelta").iterdir() if (p / "history.csv").is_file()]
    assert len(folders) == 2


@pytest.mark.parametrize("text", ["", "SRP1", "SRP1\n", "\0\1", "SRP1\nR;Ring;1;1;100;1-9\n", "SRP1\n1.2.3;0;5\n", route_file()[:900]])
def test_unusable_route_file(tmp_path, text):
    game = play(tmp_path, text)
    for _ in range(5):
        game.frame(0.02, speedKmh=100)
    delta_texts(game), game.draw("windowBrake", 420, 22), game.draw("windowSectors", 300, 374)
    assert any("route file" in label for label in game.labels())


def test_no_route_file_is_not_a_problem(tmp_path):
    game = Game("TrackCueDelta", tmp_path, track_id="test_net")
    assert not any("route file" in label for label in game.labels())


def test_route_can_be_chosen(tmp_path):
    game = play(tmp_path, route_file())
    labels = game.labels()
    road = next(label for label in labels if label.startswith("Road"))
    game.g.CLICK = road
    game.labels()
    game.g.CLICK = None
    go(game, RING, 180, 500)
    assert game.g.STORE["trackcue.route"] == "Road"
