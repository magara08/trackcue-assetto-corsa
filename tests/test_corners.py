"""corners.lua against roads of known radii. Real units: metres and degrees."""
from __future__ import annotations

import math
import random

import lupa.luajit21 as luajit
import pytest
from harness import APPS, Point, stadium

RIGHT, LEFT = 1, -1


def road(*pieces, step: float = 4, noise: float = 0, seed: int = 1) -> list[Point]:
    """Points every `step` metres along straights (length,) and arcs (radius, angle), where positive angles turn right.

    `noise` moves every point at random by about that many metres.
    """
    ds = 0.1
    x = z = heading = 0.0
    fine = [(x, z)]
    for piece in pieces:
        length, turn = piece[0], 0.0
        if len(piece) == 2:
            turn = math.radians(piece[1])
            length = piece[0] * abs(turn)
        n = round(length / ds)
        for _ in range(n):
            heading += turn / n / 2
            # heading along +Z, the right hand side is -X
            x, z = x - math.sin(heading) * length / n, z + math.cos(heading) * length / n
            heading += turn / n / 2
            fine.append((x, z))
    r = random.Random(seed)
    points = fine[:: round(step / ds)]
    return [(x + r.gauss(0, noise), z + r.gauss(0, noise)) for x, z in points] if noise else points


def turned(points: list[Point], metres: float) -> list[Point]:
    """The same closed track with the finish line `metres` further on."""
    d = 0.0
    for i in range(len(points) - 1):
        if d >= metres:
            return points[i:] + points[:i]
        d += math.dist(points[i], points[i + 1])
    raise ValueError("the track is shorter than that")


class Corners:
    def __init__(self):
        self.lua = luajit.LuaRuntime(unpack_returned_tuples=True)
        self.lua.execute(f"package.path = [[{(APPS / 'TrackCueNotes').as_posix()}/?.lua]]")
        self.m = self.lua.eval("(require('corners'))")

    def build(self, points: list[Point], closed: bool = False):
        xs, zs = (self.lua.table_from([p[i] for p in points]) for i in (0, 1))
        self.list, self.distances, self.length = self.m.build(xs, zs, closed)
        self.closed = closed
        return list(self.list.values())

    def next(self, distance: float):
        found = self.m.next(self.list, distance, self.length, self.closed)
        return found if isinstance(found, tuple) else (found,)


@pytest.fixture
def corners():
    return Corners()


# --------------------------------------------------------------------------- severity


@pytest.mark.parametrize("radius, severity", [
    (5, 1), (24.9, 1), (25, 2), (39.9, 2), (40, 3), (64.9, 3), (65, 4), (99.9, 4), (100, 5), (159.9, 5), (160, 6), (300, 6),
])
def test_severity_goes_from_1_the_slowest_to_6_the_fastest(corners, radius, severity):
    assert corners.m.severity(radius) == severity


@pytest.mark.parametrize("radius, severity", [(12, 1), (20, 1), (30, 2), (50, 3), (80, 4), (130, 5), (200, 6), (270, 6)])
@pytest.mark.parametrize("side", [RIGHT, LEFT])
def test_known_radius(corners, radius, severity, side):
    [c] = corners.build(road((200,), (radius, 90 * side), (200,)))
    assert (c.severity, c.side) == (severity, side)
    # the tightest point always reads a little tighter than the road
    assert 0.90 * radius <= c.radius <= 1.02 * radius
    assert c.angle == pytest.approx(90, abs=3)
    assert c.entry == pytest.approx(200, abs=10)
    assert c.exit == pytest.approx(200 + radius * math.pi / 2, abs=16)
    assert c.entry <= c.tightest <= c.exit


def test_points_every_10_m_read_tighter(corners):
    """Known limit: route files have a node every 10 m, and there the radius comes out up to a quarter short."""
    [c] = corners.build(road((200,), (100, 90), (200,), step=10))
    assert 75 <= c.radius <= 100


# --------------------------------------------------------------------------- shapes


def test_hairpin(corners):
    [c] = corners.build(road((200,), (15, 180), (200,)))
    assert (c.severity, c.side) == (1, RIGHT)
    assert c.angle == pytest.approx(180, abs=4)


def test_chicane_is_two_corners(corners):
    first, second = corners.build(road((200,), (30, 60), (30, -60), (200,)))
    assert (first.side, second.side) == (RIGHT, LEFT)
    assert (first.severity, second.severity) == (2, 2)
    assert first.exit < second.entry


def test_short_straight_does_not_split_a_corner(corners):
    [c] = corners.build(road((200,), (50, 40), (12,), (50, 40), (200,)))
    assert c.angle == pytest.approx(80, abs=4)
    assert len(corners.build(road((200,), (50, 40), (40,), (50, 40), (200,)))) == 2


def test_long_sweeper_is_one_fast_corner(corners):
    [c] = corners.build(road((200,), (250, 80), (200,)))
    assert c.severity == 6
    assert c.exit - c.entry > 300


def test_tightening_corner_gets_the_severity_of_its_tightest_point(corners):
    [c] = corners.build(road((200,), (150, 40), (35, 60), (200,)))
    assert c.severity == 2
    assert c.tightest > 200 + 150 * math.radians(40) - 10


def test_almost_straight_bends_have_no_note(corners):
    assert corners.build(road((200,), (400, 60), (200,))) == []  # too wide
    assert corners.build(road((200,), (80, 10), (200,))) == []  # turns too little


@pytest.mark.parametrize("seed", range(5))
def test_noise_in_the_line_of_a_straight_makes_no_corners(corners, seed):
    assert corners.build(road((3000,), noise=0.1, seed=seed)) == []


@pytest.mark.parametrize("seed", range(5))
def test_noise_does_not_hide_a_corner(corners, seed):
    [c] = corners.build(road((300,), (30, 90), (300,), noise=0.05, seed=seed))
    assert c.side == RIGHT and c.severity in (1, 2)


# --------------------------------------------------------------------------- closed roads


@pytest.mark.parametrize("mirrored, side", [(False, LEFT), (True, RIGHT)])
def test_mirrored_track_changes_side(corners, mirrored, side):
    found = corners.build(stadium(mirrored=mirrored), closed=True)
    assert [c.side for c in found] == [side, side]
    assert [c.severity for c in found] == [3, 3]


@pytest.mark.parametrize("metres", range(0, 1100, 50))
def test_same_corners_wherever_the_finish_line_is(corners, metres):
    """The radius is left out: how each point falls on the arc changes it a little."""
    found = corners.build(turned(stadium(), metres), closed=True)
    assert len(found) == 2
    assert all(c.angle == pytest.approx(180, abs=4) and 0 <= c.entry < corners.length for c in found)
    assert found[0].entry < found[1].entry


def test_finish_line_within_the_break_of_a_corner_does_not_cut_it_in_two(corners):
    # a loop whose last corner has 12 m of straight in the middle, where the line starts
    half = [(80, 90), (12,), (80, 90)]
    points = road(*half, (300,), *half, (300,))
    seam = 80 * math.pi / 2 + 6
    found = corners.build(turned(points, seam), closed=True)
    assert [round(c.angle / 10) for c in found] == [18, 18]


def test_corner_across_the_finish_line(corners):
    corners.build(turned(stadium(), 200 + 50 * math.pi / 2), closed=True)  # the line is in the middle of the first corner
    across = corners.list[2]
    assert across.entry < corners.length < across.exit
    before = corners.next(corners.length - 100)
    assert before[0].entry == across.entry and 0 < before[1] < 100
    if across.tightest > corners.length + 1:  # still ahead after the line
        after = corners.next(0.5)
        assert after[0].entry == across.entry and after[1] < 0


def test_a_circle_is_one_endless_corner(corners):
    n = 200
    points = [(60 * math.cos(2 * math.pi * i / n), 60 * math.sin(2 * math.pi * i / n)) for i in range(n)]
    [c] = corners.build(points, closed=True)
    assert c.angle == pytest.approx(360, abs=2)
    assert corners.next(100)[0].entry == c.entry


# --------------------------------------------------------------------------- next corner


def test_next_corner_and_the_one_after(corners):
    first, second = corners.build(road((200,), (30, 60), (25,), (30, -60), (200,)))
    c, left, after, gap = corners.next(100)
    assert (c.entry, after.entry) == (first.entry, second.entry)
    assert left == pytest.approx(first.entry - 100)
    assert gap == pytest.approx(second.entry - first.exit)
    assert corners.next(first.tightest - 0.1)[0].entry == first.entry
    assert corners.next(first.tightest + 0.1)[0].entry == second.entry


def test_nothing_after_the_last_corner_of_an_open_road(corners):
    _, second = corners.build(road((200,), (30, 60), (25,), (30, -60), (200,)))
    c, _, after, gap = corners.next(second.entry - 5)
    assert c.entry == second.entry and after is None and gap is None
    assert corners.next(second.tightest + 1) == (None,)


def test_first_corner_follows_the_last_on_a_closed_road(corners):
    first, second = corners.build(stadium(), closed=True)
    c, left, after, gap = corners.next(second.entry - 5)
    assert after.entry == first.entry
    assert gap == pytest.approx(first.entry + corners.length - second.exit)
    c, left, *_ = corners.next(second.tightest + 1)
    assert c.entry == first.entry and left == pytest.approx(first.entry + corners.length - second.tightest - 1)


# --------------------------------------------------------------------------- unusable lines


@pytest.mark.parametrize("closed", [True, False])
@pytest.mark.parametrize("points", [
    [], [(0, 0)], [(0, 0), (5, 5)], [(1, 1)] * 100, road((25,)), [(math.nan, 0)] * 50, [(math.inf, 0), (0, 0)] * 50,
    [(0, 4.0 * i) for i in range(50)] + [(0, math.nan)],
], ids=["empty", "one point", "two points", "same point", "25 m", "nan", "infinite", "one nan"])
def test_unusable_lines_have_no_corners(corners, points, closed):
    assert corners.build(points, closed) == []
    assert corners.next(10) == (None,)
