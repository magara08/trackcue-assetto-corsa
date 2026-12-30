"""TrackCue Delta: cases found in review that must never store a wrong lap or lose a good one."""
import pytest

from harness import Driver, Game, OpenDriver
from test_delta_timing import best, circuit, data, history, times

LENGTH = 1100
FOLDER = "TrackCueDelta/test_car__test_track"


def play(tmp_path, length=LENGTH) -> Game:
    return Game("TrackCueDelta", tmp_path, circuit(length))


def test_lap_clock_at_exactly_zero_on_the_line(tmp_path):
    """A circuit whose line is not at position 0, when the lap count goes up in a frame with the clock at 0."""
    game = play(tmp_path)
    driver = Driver(game, 150, fps=75)
    real_frame, seen = game.frame, {"laps": 0}

    def frame(dt, **car):
        if driver.laps != seen["laps"]:
            seen["laps"] = driver.laps
            car["lapTimeMs"] = 0
        car["splinePosition"] = (car["splinePosition"] + 0.05) % 1
        real_frame(dt, **car)

    game.frame = frame
    driver.lap(4)
    start, finish, sure = (float(v) for v in (data(game) / "layout.csv").read_text("utf-8").split(";"))
    assert (start, finish, sure) == (pytest.approx(0.05, abs=0.002), pytest.approx(0.05, abs=0.002), 1)
    assert min(times(game)) > 20 and best(game) > 20
    assert not list(data(game).glob("*_old_layout*"))


def test_layout_that_cannot_be_read_does_not_set_the_laps_aside(tmp_path):
    game = play(tmp_path, 3000)
    OpenDriver(game, 200, begin=0.1, end=0.8).lap(2)
    before = {p.name: p.read_bytes() for p in data(game).iterdir()}
    record = best(game)

    load, locked = Game._load, {"layout.csv"}
    Game._load = lambda self, f: None if any(f.endswith(n) for n in locked) else load(self, f)
    try:
        game = play(tmp_path, 3000)
        driver = OpenDriver(game, 150, begin=0.1, end=0.8)
        driver.lap(1)
        assert {p.name: p.read_bytes() for p in data(game).iterdir()} == before
        assert any("could not be" in label for label in game.labels())
        locked.clear()
        driver.lap(2)
    finally:
        Game._load = load
    assert best(game) == record and not list(data(game).glob("*_old_layout*"))
    assert len(history(game)) > 2 and not any("could not be" in label for label in game.labels())


def test_open_layout_waits_for_what_the_game_says_about_the_lap(tmp_path):
    """The lap count of the game can go up a moment after the finish."""
    game = play(tmp_path, 3000)
    driver = OpenDriver(game, 200, begin=0.1, end=0.8)
    driver.lap(2)
    real_frame, late = game.frame, []

    def frame(dt, **car):
        c = game.g.car
        late.append((c.lapCount, c.previousLapTimeMs, c.isLastLapValid, c.lastLapCutsCount))
        c.lapCount, c.previousLapTimeMs, c.isLastLapValid, c.lastLapCutsCount = late[max(0, len(late) - 48)]
        real_frame(dt, **car)
        c.lapCount, c.previousLapTimeMs, c.isLastLapValid, c.lastLapCutsCount = late[-1]

    game.frame = frame
    driver.valid, driver.cuts = False, 1
    driver.lap(1)
    driver.wait(2)
    assert history(game)[-1]["valid"] == "0"


@pytest.mark.parametrize("times_damaged", [1, 2])
def test_damaged_best_lap_is_kept_apart(tmp_path, times_damaged):
    Driver(play(tmp_path), 120).lap(2)
    folder = tmp_path / FOLDER
    kept = []
    for n in range(times_damaged):
        damaged = (folder / "best.csv").read_text("utf-8").replace(".", ",")
        (folder / "best.csv").write_text(damaged, "utf-8", newline="\n")
        kept.append(damaged)
        game = play(tmp_path)
        Driver(game, 100).lap(2)
        assert best(game) == pytest.approx(39.6, abs=0.05)
    names = ["best_damaged.csv", "best_damaged_2.csv"][:times_damaged]
    assert [(folder / name).read_text("utf-8") for name in names] == kept


def test_lap_that_the_game_timed_differently_is_not_valid(tmp_path):
    game = play(tmp_path)
    driver = Driver(game, 120)
    driver.lap(2)
    real_frame = game.frame

    def frame(dt, **car):
        c = game.g.car
        real, c.previousLapTimeMs = c.previousLapTimeMs, c.previousLapTimeMs + 7000
        real_frame(dt, **car)
        c.previousLapTimeMs = real

    game.frame = frame
    driver.lap(1)
    assert history(game)[-1]["valid"] == "0" and best(game) == pytest.approx(33, abs=0.01)


def test_position_that_is_not_a_number_is_ignored(tmp_path):
    game = play(tmp_path)
    driver = Driver(game, 120)
    driver.lap(2)
    game.frame(1 / 60, splinePosition=float("nan"))
    driver.lap(2)
    assert len(history(game)) == 3


def test_jump_over_the_line_is_not_a_finish(tmp_path):
    game = play(tmp_path)
    driver = Driver(game, 120)
    driver.lap(2)
    driver.to(0.7)
    driver.teleport(0.1, clock=None, event=None)
    driver.wait(4)
    assert len(history(game)) == 1


def test_sector_times_follow_the_clock_of_the_game(tmp_path):
    game = play(tmp_path)
    driver = Driver(game, 120)
    real_frame = game.frame
    game.frame = lambda dt, **car: real_frame(dt * 0.99, **car)
    driver.lap(2)
    row = history(game)[-1]
    sectors = sum(float(v) for k, v in row.items() if k.startswith("Sector"))
    assert sectors == pytest.approx(driver.finished[-1], abs=0.03)