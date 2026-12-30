"""routes.lua: reading route files and following routes over a road network, on a small invented one."""
from __future__ import annotations

import math
import random

import lupa.luajit21 as luajit
import pytest
from harness import APPS, ROOT

# A ring road of 16 nodes that turns right, and a road of 14 more that leaves it straight on at node 6:
#   Ring    closed, all around: at the fork, keep right
#   Branch  open, from node 1 to the end of the straight road: at the fork, keep left
RADIUS, HEIGHT = 76, 12
RING = [(RADIUS * math.cos(math.tau * i / 16) - RADIUS, RADIUS * math.sin(math.tau * i / 16)) for i in range(16)]
_a = math.tau * 5 / 16
STRAIGHT = [(RING[5][0] - math.sin(_a) * 33 * i, RING[5][1] + math.cos(_a) * 33 * i) for i in range(1, 15)]
NODES = RING + STRAIGHT
FORK = sum(math.dist(RING[i], RING[i + 1]) for i in range(5))
RING_LENGTH = FORK / 5 * 16
BRANCH_LENGTH = FORK + 14 * 33

NETWORK = "\n".join([
    "SRP1",
    *(f"{x:.3f};{HEIGHT};{z:.3f}" for x, z in NODES),
    f"R;Ring;1;1;{RING_LENGTH:.1f};1-16,1-1",
    "S;East;200", f"S;West;{RING_LENGTH:.1f}",
    f"F;{FORK:.1f};R;Junction",
    f"R;Branch;0;0;{BRANCH_LENGTH:.1f};1-6,17-30",
    "S;Curve;300", f"S;Straight;{BRANCH_LENGTH:.1f}",
    f"F;{FORK:.1f};L;Junction",
    "D;Ring",
])


def doc_example() -> str:
    text = (ROOT / "dev-docs" / "notes-and-routes.md").read_text("utf-8")
    return text.split("```text\n")[1].split("```")[0]


class Network:
    """A network and a car that moves over it."""

    def __init__(self, text=NETWORK):
        self.lua = luajit.LuaRuntime(unpack_returned_tuples=True)
        self.lua.execute(f"package.path = [[{(APPS / 'TrackCueNotes').as_posix()}/?.lua]]")
        self.m = self.lua.eval("(require('routes'))")
        self.net, self.problem = self.load(text)

    def load(self, text):
        found = self.m.load(text)
        return found if isinstance(found, tuple) else (found, None)

    def __getitem__(self, name: str):
        return next(r for r in self.net.routes.values() if r.name == name)

    def on(self) -> set[str]:
        return {r.name for r in self.net.routes.values() if r.on}

    def step(self, x, z, hx, hz, *, y=HEIGHT, dt=0.1):
        self.net.step(self.net, dt, x, y, z, hx, hz)

    def drive(self, nodes, *, speed: float = 20, side: float = 0, fps: float = 10):
        """Drives from node to node (numbers as in the file), yielding after every frame. `side` is metres to the right."""
        points = [NODES[i - 1] for i in nodes]
        for a, b in zip(points, points[1:]):
            length = math.dist(a, b)
            hx, hz = (b[0] - a[0]) / length, (b[1] - a[1]) / length
            frames = round(length / speed * fps)
            for i in range(frames):
                x, z = a[0] + (b[0] - a[0]) * i / frames, a[1] + (b[1] - a[1]) * i / frames
                self.step(x - hz * side, z + hx * side, hx, hz, dt=1 / fps)
                yield

    def go(self, nodes) -> None:
        for _ in self.drive(nodes):
            pass


ALL_AROUND = [*range(1, 17), 1]
TO_THE_END = [*range(1, 7), *range(17, 31)]


# --------------------------------------------------------------------------- reading files


def test_reads_the_network():
    n = Network()
    assert len(n.net.X) == 30 and n.problem is None
    ring, branch = n["Ring"], n["Branch"]
    assert (ring.closed, ring.official, branch.closed, branch.official) == (True, True, False, False)
    assert ring.len == pytest.approx(RING_LENGTH, abs=0.1)
    assert branch.len == pytest.approx(BRANCH_LENGTH, abs=0.1)
    assert n.net.default == "Ring"


def test_reads_the_example_of_the_documentation():
    n = Network(doc_example())
    [route] = n.net.routes.values()
    assert n.problem is None
    assert (route.name, route.closed, route.len) == ("Around the block", True, 240)
    assert [tuple(e.values()) for e in route.ends.values()] == [("North side", 120), ("South side", 240)]
    n.step(1, 10, 0, 1, y=0)
    assert route.on and route.m == pytest.approx(10)
    assert n.m.fork(route, 250) == (pytest.approx(110), "R")


def test_names_in_any_alphabet():
    n = Network(NETWORK.replace("Ring", "都心環状線").replace("Branch", "湾岸線"))
    assert n.net is not None, n.problem
    n.step(0, 10, 0, 1)
    assert n.on() == {"都心環状線", "湾岸線"}
    assert n.net.default == "都心環状線"
    assert n.net.pick(n.net, None, "湾岸線").name == "湾岸線"


@pytest.mark.parametrize("change", [
    lambda t: t.replace("\n", "\r\n"),
    lambda t: t + "\n",
    lambda t: t.replace("\n", "\r\n") + "\r\n\r\n",
    lambda t: "\ufeff" + t,
    lambda t: t.replace(f";{HEIGHT};", ";;"),
    lambda t: t.replace("\nD;Ring", ""),
    lambda t: t.replace("R;Branch", "R;RING"),
], ids=["CRLF", "newline at the end", "CRLF and empty lines", "UTF-8 mark", "no heights", "no default", "similar names"])
def test_harmless_differences(change):
    n = Network(change(NETWORK))
    assert n.net is not None, n.problem
    assert n["Ring"].len == pytest.approx(RING_LENGTH, abs=0.1)
    n.step(*RING[0], 0, 1)
    assert len(n.on()) == 2


@pytest.mark.parametrize("text", [None, "", "\n", "\r\n\r\n", "SRP1", "SRP1\r\n", "SRP2\n0;0;0", "\0\0\0\0", "x" * 1000, "<html></html>", 5, True])
def test_files_that_are_something_else(text):
    assert Network(text).net is None


NODE = f"0.000;{HEIGHT};0.000"


@pytest.mark.parametrize("old, new", [
    ("1-16,1-1", "1-160,1-1"),
    ("1-16,1-1", "0-16,1-1"),
    ("1-16,1-1", "16-1,1-1"),
    ("1-16,1-1", "1-99999999999999999999"),
    ("1-16,1-1", "1-16,1-"),
    ("1-16,1-1", "1-16,1"),
    ("1-16,1-1", "1-1"),
    ("1-16,1-1", "none"),
    ("1-16,1-1", "1-16,20-20"),  # the last stretch is too long
    ("1-16,1-1", "1-12"),  # does not get back to the beginning
    ("R;Ring;1", "R;Ring;x"),
    ("R;Ring;1", "R;;1"),
    ("R;Ring;1", "R;Ring"),
    ("R;Ring;1", "R;Branch;1"),  # the same name twice
    ("1-6,17-30", "1-6,17-20"),  # too short to be open
    ("S;East;200", "S;East;"),
    ("S;East;200", "S;East;2.0.0"),
    ("S;East;200", "S;East;-200"),
    ("S;East;200", "S;East;nan"),
    ("S;East;200", "S;East;900"),
    ("S;East;200\n", "S;East;200\nS;East;200\n"),
    ("S;Curve;300", "S;Curve;240"),  # the clock starts at 250 m
    ("S;Curve;300", f"S;Curve;{BRANCH_LENGTH - 140:.1f}"),  # and stops 150 m before the end
    (f"S;West;{RING_LENGTH:.1f}", "S;West;300"),
    (f"S;East;200\nS;West;{RING_LENGTH:.1f}\n", ""),
    (f"F;{FORK:.1f};R", "F;9999;R"),
    (f"F;{FORK:.1f};R", f"F;{FORK:.1f};X"),
    (f"F;{FORK:.1f};R;Junction", f"F;{FORK:.1f}"),
    ("D;Ring", "D;Rin"),
    ("D;Ring", "D;"),
    ("D;Ring", "who knows"),
    (NODE, f"0.000;{HEIGHT}"),
    (NODE, f";{HEIGHT};0.000"),
    (NODE, f"nan;{HEIGHT};0.000"),
    (NODE, f"inf;{HEIGHT};0.000"),
    (NODE, f"1e300;{HEIGHT};0.000"),
    (NODE, "0.000;high;0.000"),
    (NODE, f"0,000;{HEIGHT};0,000"),
    ("SRP1\n", "SRP1\nS;Lost;100\n"),
    ("SRP1\n", "SRP1\nF;100;R;Lost\n"),
    ("SRP1\n", "SRP1\nR;Early;0;0;1;1-2\n"),
])
def test_one_mistake_is_enough_to_reject_the_file(old, new):
    assert old in NETWORK
    n = Network(NETWORK.replace(old, new, 1))
    assert n.net is None
    assert isinstance(n.problem, str) and n.problem


def check_usable(n: Network, net) -> None:
    """Whatever load() accepts has to work in the apps."""
    assert len(net.routes) > 0
    for r in net.routes.values():
        c = n.m.cfg(r)
        ends = [c.s0, *(s[2] for s in c.sectors.values())]
        assert 0 <= c.s0 < 1 and c.length > 0
        assert ends[-1] == 1 and all(a < b for a, b in zip(ends, ends[1:]))
    for x, z in NODES[::7]:
        net.step(net, 0.1, x, HEIGHT, z, 0, 1)
    net.pick(net)


def test_file_cut_anywhere_never_fails():
    n = Network()
    second_route = NETWORK.index("\nR;Branch")
    for i in range(len(NETWORK)):
        net, _ = n.load(NETWORK[:i])
        if net:
            check_usable(n, net)
        if i < NETWORK.index("S;West") or second_route + 5 < i < NETWORK.index("S;Straight"):
            assert net is None, NETWORK[:i][-60:]


def test_damaged_files_never_fail():
    n, r = Network(), random.Random(7)
    accepted = 0
    for _ in range(1500):
        text = list(NETWORK)
        for _ in range(r.randint(1, 4)):
            i = r.randrange(len(text))
            action = r.randrange(3)
            if action == 0:
                text[i] = r.choice("0123456789;-.,\n\r RSFD\0é")
            elif action == 1:
                del text[i:i + r.randint(1, 30)]
            else:
                text[i:i] = text[r.randrange(len(text)):][:r.randint(1, 30)]
        net, _ = n.load("".join(text))
        if net:
            accepted += 1
            check_usable(n, net)
    assert 0 < accepted < 1500


def test_name_of_the_file():
    key = Network().m.key
    assert key("some_track") == "some_track"
    assert key("shuto_revival_project_beta") == key("shuto_revival_project_beta_ptb") == "shuto_revival_project"
    assert key("not_shuto_revival_project") == "not_shuto_revival_project"


# --------------------------------------------------------------------------- joining and leaving


def test_joins_every_route_that_shares_the_road():
    n = Network()
    here = (*RING[2], -math.sin(math.tau / 8), math.cos(math.tau / 8))
    n.step(*here)
    assert n.on() == {"Ring", "Branch"}
    for name in n.on():
        assert n[name].fresh
        assert n[name].m == pytest.approx(FORK * 2 / 5, abs=0.1)
    n.step(*here)
    assert not n["Ring"].fresh


@pytest.mark.parametrize("dx, heading, height, joins", [
    (17, 1, HEIGHT, True), (-17, 1, HEIGHT, True), (19, 1, HEIGHT, False),  # to the side
    (0, -1, HEIGHT, False),  # against the traffic
    (0, 1, HEIGHT + 4, True), (0, 1, HEIGHT + 6, False), (0, 1, HEIGHT - 6, False),  # on another level
])
def test_what_counts_as_being_on_a_route(dx, heading, height, joins):
    n = Network()
    n.step(dx, 1, 0, heading, y=height)
    assert ("Ring" in n.on()) == joins


@pytest.mark.parametrize("side", [-15, 0, 15])
def test_found_from_anywhere_on_the_road(side):
    for route, nodes in (("Ring", ALL_AROUND), ("Branch", TO_THE_END[:9])):
        for i in range(len(nodes) - 1):
            n = Network()
            next(n.drive(nodes[i:], side=side))
            assert route in n.on(), f"not found at node {nodes[i]}"


def test_fork_decides_between_routes():
    n = Network()
    n.go(range(1, 7))
    assert n.on() == {"Ring", "Branch"}
    n.go(range(6, 11))
    assert n.on() == {"Ring"}
    n = Network()
    n.go(TO_THE_END[:12])
    assert n.on() == {"Branch"}


def test_leaving_takes_a_moment_and_is_told_once():
    n = Network()
    n.go(range(1, 7))
    told, lost_at = [], []
    ring = n["Ring"]
    for _ in n.drive([6, *range(17, 23)]):
        told.append(bool(ring.left))
        if ring.on and ring.off > 0:
            lost_at.append(ring.m)
    assert told.count(True) == 1
    assert len(lost_at) > 10 and len(set(lost_at)) == 1  # stays where it was, and `off` tells that it is out of date
    assert ring.dist == 0


def test_teleport_leaves_and_joins_at_once():
    n = Network()
    n.go(range(1, 4))
    n.step(*STRAIGHT[1], -math.sin(_a), math.cos(_a))
    assert n["Ring"].left and n.on() == {"Branch"}
    assert n["Branch"].dist == 0 and n["Branch"].m == pytest.approx(FORK + 2 * 33, abs=0.5)


def test_wrong_way_survives_a_spin_but_not_more():
    n = Network()
    n.go([1, 2])
    for _ in range(70):
        n.step(*RING[1], 0, -1)
    assert "Ring" in n.on() and n["Ring"].back == pytest.approx(7)
    for _ in range(20):
        n.step(*RING[1], 0, -1)
    assert n.on() == set()


def test_far_from_everything():
    n = Network()
    for x, z in ((5000, 5000), (-1e7, 1e7), (math.nan, math.nan)):
        n.step(x, z, 0, 1)
        assert n.on() == set()
    for _ in range(3):
        n.step(0, 0, 0, 1)
    assert n.on() == {"Ring", "Branch"}


# --------------------------------------------------------------------------- start and finish


def test_lap_of_a_closed_route():
    n = Network()
    positions = [n["Ring"].s for _ in n.drive(ALL_AROUND + [2, 3])]
    drops = [i for i, (a, b) in enumerate(zip(positions, positions[1:])) if b < a]
    assert len(drops) == 1  # only goes back at the finish
    assert positions[drops[0]] > 0.99 and positions[drops[0] + 1] < 0.01
    assert n["Ring"].dist == pytest.approx(RING_LENGTH + 2 * FORK / 5, abs=3)
    c = n.m.cfg(n["Ring"])
    assert (c.s0, c.closed) == (0, True)
    assert [tuple(s.values()) for s in c.sectors.values()] == [("East", pytest.approx(200 / RING_LENGTH, abs=1e-3)), ("West", 1)]


def test_open_route_starts_and_finishes_inside_the_road():
    n = Network()
    branch = n["Branch"]
    c = n.m.cfg(branch)
    assert not c.closed
    assert c.length == pytest.approx(BRANCH_LENGTH - 150, abs=0.1)
    assert c.s0 == pytest.approx(250 / c.length, abs=1e-3)
    started = finished = None
    before = 0
    for _ in n.drive(TO_THE_END):
        if started is None and branch.s >= c.s0:
            started = branch.m
        if branch.s < before:
            assert finished is None
            finished = branch.m
        before = branch.s
    assert started == pytest.approx(250, abs=3)
    assert finished == pytest.approx(BRANCH_LENGTH - 150, abs=3)


def test_open_route_is_not_joined_at_its_end():
    n = Network()
    n.go(range(26, 31))
    assert n.on() == set()


# --------------------------------------------------------------------------- choosing


def test_official_and_known_routes_go_first():
    n = Network()
    n.go(range(1, 4))
    pick = n.net.pick
    assert pick(n.net).name == "Ring"  # official
    n["Ring"].official = False
    n["Branch"].laps = 3
    assert pick(n.net).name == "Branch"
    assert pick(n.net, None, "Ring").name == "Ring"  # chosen by hand
    assert pick(n.net, None, "gone").name == "Branch"


def test_a_slightly_better_route_does_not_take_over():
    n = Network()
    n.go(range(1, 4))
    ring, branch = n["Ring"], n["Branch"]
    ring.official = False
    ring.laps = branch.laps = 1
    branch.dist = ring.dist + 300
    assert n.net.pick(n.net, ring).name == "Ring"
    branch.dist = ring.dist + 500
    assert n.net.pick(n.net, ring).name == "Branch"


def test_no_route_when_the_car_is_on_none():
    n = Network()
    assert n.net.pick(n.net) is None
    assert n.net.pick(n.net, n["Ring"]) is None


# --------------------------------------------------------------------------- forks


def test_side_to_take_at_the_fork():
    n = Network()
    n.go([1, 2])
    n.step(*RING[1], 0, 1)
    ahead = FORK * 4 / 5
    assert n.m.fork(n["Ring"], 250) == (pytest.approx(ahead, abs=0.2), "R")
    assert n.m.fork(n["Branch"], 250) == (pytest.approx(ahead, abs=0.2), "L")
    assert n.m.fork(n["Ring"], ahead - 1) is None


def test_forks_behind_come_back_on_the_next_lap_only_if_closed():
    n = Network()
    n.go(TO_THE_END[:10])
    assert n.m.fork(n["Branch"], 9999) is None
    n = Network()
    n.go(range(1, 13))
    left, side = n.m.fork(n["Ring"], 9999)
    assert side == "R" and left == pytest.approx(RING_LENGTH - n["Ring"].m + FORK, abs=0.2)


def test_nearest_fork_first_across_the_finish():
    extra = f"F;{RING_LENGTH - 60:.1f};L;Before the finish\nF;5;R;After it\n"
    n = Network(NETWORK.replace("R;Branch", extra + "R;Branch"))
    n.go([13, 14])
    left, side = n.m.fork(n["Ring"], 250)
    assert side == "L" and left == pytest.approx(RING_LENGTH - 60 - n["Ring"].m, abs=0.2)
    n.go([14, 15, 16])
    assert n.m.fork(n["Ring"], 250)[1] == "R"


def test_no_fork_on_a_route_the_car_is_not_on():
    n = Network()
    assert n.m.fork(n["Ring"], 9999) is None
