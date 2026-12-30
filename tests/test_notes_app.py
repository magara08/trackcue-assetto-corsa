"""TrackCue Notes as a whole: what the window shows while driving, and when it has to stay empty."""
from __future__ import annotations

import configparser
import math
import re

import pytest
from harness import APPS, Game, Track, stadium
from test_corners import road, turned

APP = "TrackCueNotes"
WINDOW = ("windowNotes", 220, 100)
LAP = Track(stadium()).length
CORNER = 200  # metres from the finish line of stadium() to its first corner


class Notes(Game):
    """The app and a car, placed by metres."""

    def __init__(self, docs, track: Track | None = None, *, routes: str | None = None, options: dict | None = None, **game):
        if routes is not None:
            folder = docs / "TrackCueDelta" / "routes"
            folder.mkdir(parents=True)
            (folder / f"{game.get('track_id', 'test_track')}.csv").write_bytes(routes.encode("utf-8"))
        super().__init__(APP, docs, track, **game)

    def show(self, metres: float | None = None, *, speed: float = 120, dt: float = 1 / 60, **car) -> list[str]:
        """Texts of the window after one frame with the car at that point of the track, or where it is."""
        if metres is not None:
            s = metres / self.track.length
            self.place(s)
            car.setdefault("splinePosition", s)
        self.frame(dt, speedKmh=speed, **car)
        return self.draw(*WINDOW)

    def click(self, checkbox: str) -> None:
        self.g.CLICK = checkbox
        self.labels()
        self.g.CLICK = None

    def turn_around(self) -> None:
        look = self.g.car.look
        look.x, look.z = -look.x, -look.z


@pytest.fixture
def notes(tmp_path):
    return Notes(tmp_path, Track(stadium()))


def triangles(svg: str) -> list[list[tuple[float, float]]]:
    return [[tuple(map(float, p.split(","))) for p in points.split()] for points in re.findall(r'<polygon points="([^"]+)"', svg)]


def clockwise(triangle) -> bool:
    (ax, ay), (bx, by), (cx, cy) = triangle
    return (bx - ax) * (cy - ay) - (by - ay) * (cx - ax) > 0  # on screen, where y goes down


# --------------------------------------------------------------------------- the note


def test_shows_severity_and_distance(notes):
    assert notes.show(CORNER - 100, speed=120) == ["3", "100 m"]


@pytest.mark.parametrize("left, text", [
    (0.5, "5 m"), (7, "5 m"), (8, "10 m"), (52, "50 m"), (53, "55 m"), (99, "100 m"), (104, "100 m"), (106, "110 m"), (164, "160 m"),
])
def test_distance_rounding(notes, left, text):
    entry = find_entry(notes)
    assert notes.show(entry - left, speed=300)[1] == text


def find_entry(notes) -> float:
    """Metres to the entry of the first corner, as the app sees it."""
    notes.show(100, speed=300)
    lua = notes.lua.eval("""function(update)
      for i = 1, 60 do
        local name, value = debug.getupvalue(update, i)
        if name == 'note' then return value.distance end
      end
    end""")
    return 100 + lua(notes.g.script.update)


def test_distance_goes_away_inside_the_corner_and_the_note_after_its_tightest_point(notes):
    assert notes.show(CORNER + 5) == ["3", ""]
    assert notes.show(CORNER + 100, speed=60) == []


@pytest.mark.parametrize("speed, seconds, reach", [(100, 6, 166.7), (100, 3, 83.3), (0, 6, 60), (30, 6, 60)])
def test_seconds_ahead(tmp_path, speed, seconds, reach):
    """The note appears when the corner is that many seconds away, and never closer than 60 m."""
    n = Notes(tmp_path, Track(stadium()))
    entry = find_entry(n)
    n.g.ui.slider = n.lua.eval(f"function(id, value) return id == '##ahead' and {seconds} or value end")
    n.labels()
    assert n.show(entry - reach - 2, speed=speed) == []
    assert n.show(entry - reach + 2, speed=speed) != []


def test_never_more_than_500_m_ahead(tmp_path):
    n = Notes(tmp_path, Track(road((900,), (50, 90), (100,)), closed=False))
    assert n.show(380, speed=400) == []
    assert n.show(410, speed=400) == ["3", "490 m"]


@pytest.mark.parametrize("speed", [0, 60, 200, 350])
def test_whole_lap(notes, speed):
    seen = set()
    for i in range(400):
        seen.update(notes.show(LAP * i / 400, speed=speed)[:1])
    assert seen == {"3"}


# --------------------------------------------------------------------------- linked corners


@pytest.fixture
def chicane(tmp_path):
    return Notes(tmp_path, Track(road((300,), (30, 60), (20,), (70, -60), (300,)), closed=False))


def test_linked_corner(chicane):
    assert chicane.show(247) == ["2", "50 m", "4"]


def test_linked_corner_can_be_turned_off(chicane):
    chicane.click("Show the next corner too when they are linked")
    assert chicane.show(247) == ["2", "50 m"]


def test_corners_far_apart_are_not_linked(tmp_path):
    n = Notes(tmp_path, Track(road((300,), (30, 60), (60,), (70, -60), (300,)), closed=False))
    assert n.show(247) == ["2", "50 m"]


def test_fast_bends_can_be_left_out(tmp_path):
    n = Notes(tmp_path, Track(road((300,), (220, 40), (100,), (30, 90), (100,)), closed=False))
    assert n.show(250)[0] == "6"
    n.click("Include fast bends (6)")
    assert n.show(250, speed=60) == []
    assert n.show(500, speed=120)[0] == "2"


# --------------------------------------------------------------------------- the finish line


def test_linked_across_the_finish_line(tmp_path):
    # two corners 35 m apart with the finish between them
    loop = Track(stadium(straight=35, radius=30))
    n = Notes(tmp_path, loop)
    before = loop.length - 60
    severity, distance, linked = n.show(before)
    assert (severity, linked) == ("2", "2") and 70 <= int(distance.split()[0]) <= 80


def test_corner_across_the_finish_line_stays(tmp_path):
    # the finish 5 m into a corner of 157 m: the note must be the same right before and after it
    n = Notes(tmp_path, Track(turned(stadium(), CORNER + 5)))
    length = n.track.length
    assert n.show(length - 60)[0] == "3"
    assert n.show(length - 1) == ["3", ""]
    assert n.show(length * 0.999999) == ["3", ""]
    assert n.show(0) == ["3", ""]
    assert n.show(1) == ["3", ""]


def test_next_corner_seen_from_before_the_finish_line(tmp_path):
    n = Notes(tmp_path, Track(turned(stadium(), 150)))  # first corner 50 m after the line
    assert n.show(n.track.length - 40)[0] == "3"
    assert 80 <= int(n.show(n.track.length - 40)[1].split()[0]) <= 95


def test_nothing_past_the_end_of_an_open_track(tmp_path):
    n = Notes(tmp_path, Track(road((100,), (30, 90), (300,), (30, 90), (60,)), closed=False))
    end = n.track.length
    last = end - 60 - 47
    assert n.show(last - 30) == ["2", "30 m"]  # the first corner is not linked to the last one
    for metres in (end - 50, end - 10, end - 1, end):
        assert n.show(metres, speed=300) == []


# --------------------------------------------------------------------------- when there is nothing to show


def test_empty_before_the_first_frame(notes):
    assert notes.draw(*WINDOW) == []
    assert notes.svg() == ""


@pytest.mark.parametrize("state", ["isReplayActive", "isInMainMenu"])
def test_note_goes_in_replays_and_menus(notes, state):
    assert notes.show(CORNER - 50) != []
    notes.g.sim[state] = True
    assert notes.show() == []
    notes.g.sim[state] = False
    assert notes.show() != []


def test_pause_keeps_the_note_of_the_place(notes):
    before = notes.show(CORNER - 50)
    notes.g.sim.isPaused = True
    assert notes.show(dt=0) == before
    assert notes.show() == before


def test_far_from_the_line(notes):
    assert notes.show(CORNER - 50) != []
    notes.g.car.position.x += 39
    assert notes.show() != []
    notes.g.car.position.x += 2
    assert notes.show() == []


@pytest.mark.parametrize("metres", [CORNER - 50, LAP - 1, LAP])
def test_wrong_way(notes, metres):
    assert notes.show(metres, speed=300) != []
    notes.turn_around()
    assert notes.show(speed=300) == []


@pytest.mark.parametrize("s", [-1, -0.001, 1.001, math.nan, math.inf])
def test_positions_outside_the_track(notes, s):
    notes.show(CORNER - 50)
    assert notes.show(splinePosition=s) == []


def test_teleport(notes):
    assert notes.show(CORNER - 50) != []
    assert notes.show(CORNER + 200, speed=60) == []
    assert notes.show(CORNER - 50) != []


def test_no_car_yet(notes):
    notes.show(CORNER - 50)
    notes.g.ac.getCar = lambda i: None
    assert notes.show() == []


NO_LINE = "This layout has no track line, so there are no notes here."


@pytest.mark.parametrize("track, length", [(None, None), (None, 5000), (Track(stadium()), 0), (Track(stadium()), 100)],
                         ids=["no line", "no line but a length", "length 0", "length 100"])
def test_tracks_without_notes(tmp_path, track, length):
    n = Notes(tmp_path, track, length=length)
    for s in (0, 0.3, 1):
        assert n.show(splinePosition=s) == []
    assert n.labels()[-1] == NO_LINE


@pytest.mark.parametrize("track", [
    Track(stadium(20, 10)), Track(stadium(5, 16)), Track(road((101,)), closed=False), Track(road((60,), (15, 170), (10,)), closed=False),
    Track([(0.0, 0.0), (0.0, 0.0)] * 60 + [(0.0, 110.0)], closed=False),
], ids=["100 m loop", "almost a circle", "drag strip", "hairpin", "repeated points"])
def test_very_short_tracks(tmp_path, track):
    n = Notes(tmp_path, track)
    for speed in (0, 100, 300):
        for i in range(101):
            n.show(track.length * i / 100, speed=speed)
    n.labels()


# --------------------------------------------------------------------------- drawing


@pytest.mark.parametrize("mirrored, points_right", [(False, False), (True, True)])
def test_side_of_the_arrow(tmp_path, mirrored, points_right):
    n = Notes(tmp_path, Track(road((200,), (30, 90 if mirrored else -90), (200,)), closed=False))
    n.show(150)
    [head] = triangles(n.svg())
    assert clockwise(head)
    tip, a, b = head
    assert (tip[0] > (a[0] + b[0]) / 2) == points_right


@pytest.mark.parametrize("angle", [20, 45, 60, 90, 120, 150, 180, 270, 350])
@pytest.mark.parametrize("side", [1, -1])
@pytest.mark.parametrize("size", [(220, 100), (110, 50), (660, 300), (500, 100)])
def test_every_arrow_can_be_drawn_and_fits(tmp_path, angle, side, size):
    """The game skips triangles that are not clockwise on screen, so a mirrored arrow would lose its head."""
    n = Notes(tmp_path, Track(road((200,), (30, angle * side), (200,)), closed=False))
    n.show(150)
    n.draw("windowNotes", *size)
    heads = triangles(n.svg())
    assert len(heads) == 1 and all(map(clockwise, heads))
    k = min(size[0] / 220, size[1] / 100)
    points = heads[0] + [tuple(map(float, p.split(","))) for line in re.findall(r'<polyline points="([^"]+)"', n.svg()) for p in line.split()]
    assert all(11 * k <= x <= 89 * k and 11 * k <= y <= 89 * k for x, y in points)


def test_linked_arrows_on_both_sides(chicane):
    chicane.show(250)
    big, small = triangles(chicane.svg())
    assert clockwise(big) and clockwise(small)
    assert big[0][0] > (big[1][0] + big[2][0]) / 2  # right
    assert small[0][0] < (small[1][0] + small[2][0]) / 2  # and then left


def test_no_background_when_transparent(notes):
    notes.show(CORNER - 50)
    assert "<rect" in notes.svg()
    notes.g.ui.slider = notes.lua.eval("function(id, value) return id == '##alpha' and 0 or value end")
    notes.labels()
    notes.show(CORNER - 50)
    assert "<rect" not in notes.svg() and "<text" in notes.svg()


def test_look(chicane, tmp_path):
    """The look is part of the app: change this only on purpose."""
    chicane.show(250)
    assert chicane.svg() == LOOK_CORNERS
    n = Notes(tmp_path / "city", routes=network()[0])
    n.g.car.position.z = 100
    n.show(speed=60)
    assert n.svg() == LOOK_FORK


LOOK_CORNERS = """\
<rect x="0.0" y="0.0" width="220.0" height="100.0" rx="8.0" fill="rgba(10,13,15,0.700)"/>
<polyline points="30.6,83.4 30.6,56.4 30.7,54.8 30.9,53.1 31.2,51.4 31.7,49.8 32.2,48.2 32.9,46.6 33.7,45.1 34.6,43.7 35.6,42.3 36.7,41.0 37.9,39.8 39.2,38.7 40.5,37.7 42.0,36.8 56.0,28.7" fill="none" stroke="rgba(255,128,51,1.000)" stroke-width="9.2" stroke-linejoin="round"/>
<polygon points="69.4,21.0 63.0,40.9 49.0,16.6" fill="rgba(255,128,51,1.000)"/>
<text x="121.0" y="46.5" font-size="40.0" font-weight="700" text-anchor="middle" fill="rgba(255,128,51,1.000)">2</text>
<text x="130.0" y="83.4" font-size="16.0" font-weight="700" text-anchor="middle" fill="rgba(255,255,255,1.000)">45 m</text>
<polyline points="193.2,47.8 193.2,35.1 193.1,34.3 193.0,33.5 192.9,32.7 192.7,31.9 192.4,31.1 192.1,30.4 191.7,29.7 191.3,29.0 190.8,28.4 190.3,27.8 189.7,27.2 189.1,26.7 188.5,26.2 187.8,25.8 181.2,21.9" fill="none" stroke="rgba(242,230,76,1.000)" stroke-width="4.3" stroke-linejoin="round"/>
<polygon points="174.8,18.3 184.5,16.2 177.8,27.7" fill="rgba(242,230,76,1.000)"/>
<text x="184.0" y="81.5" font-size="19.2" font-weight="700" text-anchor="middle" fill="rgba(242,230,76,1.000)">4</text>"""

LOOK_FORK = """\
<rect x="0.0" y="0.0" width="220.0" height="100.0" rx="8.0" fill="rgba(10,13,15,0.700)"/>
<polyline points="50.0,56.0 24.0,18.0" fill="none" stroke="rgba(255,255,255,0.250)" stroke-width="9.0" stroke-linejoin="round"/>
<polyline points="50.1,70.2 50.1,50.0 68.9,27.7" fill="none" stroke="rgba(115,184,255,1.000)" stroke-width="7.6" stroke-linejoin="round"/>
<polygon points="77.1,17.8 77.9,35.1 60.0,20.2" fill="rgba(115,184,255,1.000)"/>
<text x="153.0" y="57.6" font-size="22.4" font-weight="700" text-anchor="middle" fill="rgba(255,255,255,1.000)">190 m</text>"""


# --------------------------------------------------------------------------- road networks


def network(*, spacing: float = 10) -> tuple[str, list, list]:
    """Two routes that share a straight of 300 m and a fork:
    Loop turns right there with a radius of 50 m and comes back; Exit goes straight on, 5 m higher after a while."""
    loop = road((300,), (50, 180), (300,), (50, 180), step=spacing)
    leave = [(0.0, 300.0 + spacing * i) for i in range(1, 61)]
    nodes = [*((x, 0, z) for x, z in loop), *((x, min(5, i), z) for i, (x, z) in enumerate(leave))]
    n, straight = len(loop), round(300 / spacing) + 1
    length = Track(loop).length
    return "\n".join([
        "SRP1", *(f"{x:.2f};{y};{z:.2f}" for x, y, z in nodes),
        f"R;Loop;1;1;{length:.0f};1-{n},1-1", f"S;All;{length:.0f}", "F;290;R;Junction",
        f"R;Exit;0;0;900;1-{straight},{n + 1}-{n + 60}", "S;All;900", "F;290;L;Junction",
    ]), loop, loop[:straight] + leave


class OnRoute:
    """Drives along points over a road network."""

    def __init__(self, notes: Notes, points, start: float = 0):
        self.notes, self.track, self.at = notes, Track(points, closed=False), start

    def to(self, metres: float, *, speed: float = 120, fps: float = 20) -> list[str]:
        car = self.notes.g.car
        shown = []
        while self.at < metres:
            self.at = min(metres, self.at + speed / 3.6 / fps)
            (x, z), (x2, z2) = self.track.at(self.at / self.track.length), self.track.at((self.at + 1) / self.track.length)
            d = math.dist((x, z), (x2, z2)) or 1
            car.position.x, car.position.z, car.look.x, car.look.z = x, z, (x2 - x) / d, (z2 - z) / d
            shown = self.notes.show(speed=speed, dt=1 / fps)
        return shown


@pytest.fixture
def city(tmp_path):
    text, loop, leave = network()
    n = Notes(tmp_path, routes=text)
    n.loop, n.leave = loop, leave
    return n


def test_fork_first_and_then_the_corner(city):
    drive = OnRoute(city, city.loop)
    assert drive.to(50, speed=30) == ["240 m"]  # fork
    [head] = triangles(city.svg())
    assert clockwise(head) and head[0][0] > (head[1][0] + head[2][0]) / 2  # keep right
    assert drive.to(295) == ["3", "5 m"]  # corner
    assert drive.to(500, speed=30) == []


def test_fork_to_the_left(city):
    city.g.STORE["trackcue.route"] = "Exit"  # chosen in TrackCue Delta
    assert OnRoute(city, city.leave).to(100) == ["190 m"]
    [head] = triangles(city.svg())
    assert clockwise(head) and head[0][0] < (head[1][0] + head[2][0]) / 2


def test_forks_can_be_turned_off(city):
    city.click("Show which way to go at route forks")
    assert OnRoute(city, city.loop).to(50, speed=30) == []


def test_last_corner_and_fork_of_the_next_lap_on_a_closed_route(city):
    lap = Track(city.loop).length
    drive = OnRoute(city, city.loop + city.loop[:10], start=700)
    assert drive.to(lap - 150) == ["3", ""]  # last corner
    assert drive.to(lap + 60) == ["230 m"]  # the fork of the next lap
    assert city.labels()[-1].startswith("Following the route")


def test_note_goes_as_soon_as_the_car_takes_another_road(city):
    """The app needs a moment to be sure that the route was left, and its distances are out of date by then."""
    drive = OnRoute(city, city.leave)
    drive.to(300)
    texts = [drive.to(m, speed=60) for m in range(302, 420, 2)]
    lost = next(i for i, t in enumerate(texts) if not t)
    assert 302 + 2 * lost < 350  # 18 m to the side of the loop
    assert not any(texts[lost:])


def test_nothing_when_facing_the_wrong_way_on_a_route(city):
    drive = OnRoute(city, city.loop)
    assert drive.to(200) != []
    city.turn_around()
    assert city.show() == []
    city.turn_around()
    assert city.show() != []


def test_nothing_away_from_the_routes(city):
    drive = OnRoute(city, city.loop)
    drive.to(200)
    city.g.car.position.x += 1000
    assert city.show() == []


@pytest.mark.parametrize("state", ["isReplayActive", "isInMainMenu"])
def test_route_note_goes_in_replays_and_menus(city, state):
    OnRoute(city, city.loop).to(200)
    city.g.sim[state] = True
    assert city.show() == []


def test_first_frames_and_pause_on_a_route(city):
    assert city.show(dt=0) == []
    OnRoute(city, city.loop).to(200)
    before = city.draw(*WINDOW)
    assert before and city.show(dt=0) == before


@pytest.mark.parametrize("damage", [
    lambda t: "", lambda t: t[:len(t) // 2], lambda t: t.replace("1-1", "1-9999"), lambda t: "SRP1\n", lambda t: "garbage",
], ids=["empty", "cut", "wrong nodes", "no routes", "garbage"])
def test_wrong_route_file_is_ignored_and_told_in_the_settings(tmp_path, damage):
    n = Notes(tmp_path, Track(stadium()), routes=damage(network()[0]))
    assert n.show(CORNER - 50) != []  # the track line still works
    assert any("route file" in label for label in n.labels())


def test_windows_route_file(tmp_path):
    text, loop, _ = network()
    n = Notes(tmp_path, routes=text.replace("\n", "\r\n") + "\r\n")
    assert OnRoute(n, loop).to(50, speed=30) == ["240 m"]


def test_route_file_of_the_map_with_many_versions(tmp_path):
    """The only track id with a rule of its own."""
    text, loop, _ = network()
    folder = tmp_path / "TrackCueDelta" / "routes"
    folder.mkdir(parents=True)
    (folder / "shuto_revival_project.csv").write_text(text, "utf-8")
    n = Notes(tmp_path, track_id="shuto_revival_project_beta")
    assert OnRoute(n, loop).to(50, speed=30) == ["240 m"]


# --------------------------------------------------------------------------- settings and manifest


def test_settings(notes):
    labels = notes.labels()
    assert labels[-1] == "2 corners found on this layout. 1 is the slowest, 6 the fastest."
    assert not any("fork" in label or "route" in label for label in labels)


def test_manifest(tmp_path):
    ini = configparser.ConfigParser(strict=False)
    text = (APPS / APP / "manifest.ini").read_text("utf-8")
    ini.read_string(text)
    about = ini["ABOUT"]
    assert re.fullmatch(r"\d+\.\d+\.\d+", about["VERSION"])
    assert about["REQUIRED_VERSION"] == "3465"
    script = Game(APP, tmp_path).g.script
    for name in re.findall(r"^FUNCTION_MAIN = (\w+)$", text, re.M):
        assert script[name], name
