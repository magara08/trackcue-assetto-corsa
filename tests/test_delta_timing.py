"""TrackCue Delta on closed circuits: which laps are saved, their times, sectors, live delta and prediction."""
import math

import pytest

from harness import Driver, Game, Track, stadium


def circuit(length: float) -> Track:
    return Track(stadium(straight=length * 0.36, radius=length * 0.28 / (2 * math.pi)))


def data(game: Game):
    return game.docs / "TrackCueDelta" / "test_car__test_track"


def history(game: Game) -> list[dict[str, str]]:
    file = data(game) / "history.csv"
    if not file.is_file():
        return []
    head, *rows = file.read_text("utf-8").splitlines()
    return [dict(zip(head.split(";"), r.split(";"))) for r in rows]


def best(game: Game) -> float | None:
    file = data(game) / "best.csv"
    return float(file.read_text("utf-8").split(";")[1]) if file.is_file() else None


def times(game: Game) -> list[float]:
    return [float(r["time"]) for r in history(game)]


def delta_texts(game: Game) -> list[str]:
    return game.draw("windowDelta", 420, 104)


def seconds(text: str) -> float:
    minutes, rest = text.split(":")
    return int(minutes) * 60 + float(rest)


# ----------------------------------------------------------------- every lap counts


@pytest.mark.parametrize("length, kmh, fps", [(1100, 150, 30), (400, 180, 20), (3000, 320, 12), (1100, 97, 144), (5000, 250, 60)])
def test_no_lap_is_dropped(tmp_path, length, kmh, fps):
    game = Game("TrackCueDelta", tmp_path, circuit(length))
    driver = Driver(game, kmh, fps=fps)
    driver.lap(11)
    # the first crossing of the line only ends the way out of the pits
    assert times(game) == pytest.approx(driver.finished[1:], abs=0.0011)


def test_first_lap_after_standing_exactly_on_the_line(tmp_path):
    game = Game("TrackCueDelta", tmp_path, circuit(1100))
    driver = Driver(game, 150, fps=30, start=0.0)
    driver.lap(3)
    assert len(history(game)) == 2


# ----------------------------------------------------------------- jumps


@pytest.mark.parametrize("metres", [0, 10, -10])
def test_restart_near_the_current_position_starts_over(tmp_path, metres):
    game = Game("TrackCueDelta", tmp_path, circuit(1100))
    driver = Driver(game, 120)
    driver.lap(2)
    driver.to(0.6)
    driver.restart(0.6 + metres / 1100)
    driver.lap(3)
    laps = driver.finished
    assert times(game) == pytest.approx([laps[1], laps[3], laps[4]], abs=0.002)
    assert best(game) == pytest.approx(33, abs=0.05)


def test_restart_across_the_line_is_not_a_lap(tmp_path):
    game = Game("TrackCueDelta", tmp_path, circuit(1100))
    driver = Driver(game, 120)
    driver.lap(2)
    driver.to(0.997)
    driver.restart(0.002)
    driver.lap(1)
    assert len(history(game)) == 1


@pytest.mark.parametrize("event", ["carJumped", "sessionStart"])
def test_teleport_near_the_current_position_starts_over(tmp_path, event):
    game = Game("TrackCueDelta", tmp_path, circuit(1100))
    driver = Driver(game, 120)
    driver.lap(2)
    driver.to(0.6)
    driver.teleport(0.605, event=event)
    driver.lap(1)
    assert len(history(game)) == 1
    assert best(game) == pytest.approx(33, abs=0.05)


def test_lap_that_disagrees_with_the_game_is_not_a_record(tmp_path):
    game = Game("TrackCueDelta", tmp_path, circuit(1100))
    driver = Driver(game, 120)
    driver.lap(2)
    real = best(game)
    driver.speed = lambda s: 150
    driver.to(0.5)
    driver.clock -= 5  # the game measures five seconds less than the app
    driver.lap(1)
    assert len(history(game)) == 2
    assert best(game) == real


def test_lap_after_the_disagreement_can_be_a_record(tmp_path):
    game = Game("TrackCueDelta", tmp_path, circuit(1100))
    driver = Driver(game, 120)
    driver.to(0.5)
    driver.clock -= 5
    driver.lap(1)
    assert best(game) is None
    driver.lap(1)
    assert best(game) == pytest.approx(33, abs=0.05)


def test_game_line_a_little_after_the_end_of_the_track_line(tmp_path):
    """The game counts the lap 24 m (1.4 s) after position 0. That is still the same point for the app."""
    game = Game("TrackCueDelta", tmp_path, circuit(1100))
    driver = Driver(game, 60)
    real_frame, shift = game.frame, 24 / 1100
    game.frame = lambda dt, **car: real_frame(dt, **{**car, "splinePosition": (car["splinePosition"] + shift) % 1})
    for v in 60, 60, 90, 90, 90:
        driver.speed = lambda s, v=v: v
        driver.lap(1)
    assert len(history(game)) == 4
    assert best(game) == pytest.approx(1100 / 25, abs=0.05)


def test_stutter_does_not_end_the_lap(tmp_path):
    game = Game("TrackCueDelta", tmp_path, circuit(2500))
    driver = Driver(game, 288)
    driver.lap(1)
    for s in 0.3, 0.98:
        driver.to(s)
        driver.fps = 1 / 0.75
        driver.step()
        driver.fps = 60
    driver.lap(1)
    assert len(history(game)) == len(driver.finished) - 1


def test_jump_without_event_still_ends_the_lap(tmp_path):
    game = Game("TrackCueDelta", tmp_path, circuit(2500))
    driver = Driver(game, 200)
    driver.lap(2)
    driver.to(0.3)
    driver.teleport(0.6, event=None)
    driver.lap(1)
    assert len(history(game)) == 1


# ----------------------------------------------------------------- validity


@pytest.mark.parametrize("valid, cuts, counts", [(True, 0, True), (True, 1, True), (False, 0, True), (False, 1, False)])
def test_validity_rule(tmp_path, valid, cuts, counts):
    game = Game("TrackCueDelta", tmp_path, circuit(1100))
    driver = Driver(game, 120)
    driver.lap(1)
    driver.valid, driver.cuts = valid, cuts
    driver.lap(1)
    assert history(game)[0]["valid"] == ("1" if counts else "0")
    assert (best(game) is not None) == counts


def test_validity_flag_of_the_lap_event_is_ignored(tmp_path):
    """The game was seen reporting valid = true there for a lap with a cut."""
    game = Game("TrackCueDelta", tmp_path, circuit(1100))
    driver = Driver(game, 120)
    driver.lap(1)
    driver.valid, driver.cuts = False, 1
    fire = game.g.fire
    game.g.fire = lambda name, *a: fire(name, *((a[0], a[1], True, *a[3:]) if name == "lapCompleted" else a))
    driver.lap(1)
    assert history(game)[0]["valid"] == "0"


@pytest.mark.parametrize("where", [0.12, 0.5, 0.95])
def test_lap_with_autopilot_never_counts(tmp_path, where):
    game = Game("TrackCueDelta", tmp_path, circuit(1100))
    driver = Driver(game, 120)
    driver.lap(2)
    driver.speed = lambda s: 150
    driver.to(0.999)
    driver.lap(1)
    before, sectors = best(game), (data(game) / "sectors.csv").read_text("utf-8").splitlines()
    driver.speed = lambda s: 200
    driver.to(where)
    game.g.car.isAIControlled = True
    driver.wait(0.2)
    game.g.car.isAIControlled = False
    driver.to(0.999)
    driver.speed = lambda s: 100
    driver.lap(1)
    assert history(game)[-1]["valid"] == "0"
    assert best(game) == before
    after = (data(game) / "sectors.csv").read_text("utf-8").splitlines()
    assert [r.split(";")[:2] for r in after] == [r.split(";")[:2] for r in sectors]
    driver.speed = lambda s: 160
    driver.lap(2)
    assert history(game)[-1]["valid"] == "1" and best(game) < before


# ----------------------------------------------------------------- times and sectors


def test_sectors_add_up_to_the_lap(tmp_path):
    game = Game("TrackCueDelta", tmp_path, circuit(2500))
    driver = Driver(game, lambda s: 140 + 60 * math.sin(s * 2 * math.pi), fps=50)
    driver.lap(4)
    for row in history(game):
        parts = [float(v) for k, v in row.items() if k.startswith("Sector")]
        assert len(parts) == 5
        assert sum(parts) == pytest.approx(float(row["time"]), abs=0.004)


def test_ideal_lap_is_not_lower_than_identical_laps(tmp_path):
    game = Game("TrackCueDelta", tmp_path, circuit(2500))
    driver = Driver(game, 187, fps=25)  # one frame is 40 ms
    driver.lap(2)
    driver.wait(4)
    texts = delta_texts(game)
    ideal = seconds(texts[texts.index("IDEAL") + 1])
    assert ideal == pytest.approx(best(game), abs=0.004)


def test_best_sectors_and_ideal_come_from_different_laps(tmp_path):
    game = Game("TrackCueDelta", tmp_path, circuit(2500))
    driver = Driver(game, 180)
    driver.lap(1)
    driver.speed = lambda s: 200 if s < 0.5 else 160
    driver.lap(1)
    driver.speed = lambda s: 160 if s < 0.5 else 200
    driver.lap(1)
    rows = [[float(v) for v in r.split(";")[1:]] for r in (data(game) / "sectors.csv").read_text("utf-8").splitlines()[1:]]
    fast, slow = 500 / (200 / 3.6), 500 / (160 / 3.6)
    assert [r[0] for r in rows] == pytest.approx([fast, fast, (fast + 500 / (180 / 3.6)) / 2, fast, fast], abs=1.2)
    assert rows[0][0] == pytest.approx(fast, abs=0.25) and rows[4][0] == pytest.approx(fast, abs=0.05)
    assert rows[0][1] >= rows[0][0] and rows[1][1] == pytest.approx(slow, abs=0.05)
    assert sum(r[0] for r in rows) < best(game)


def test_sector_with_four_wheels_off_is_not_a_best(tmp_path):
    game = Game("TrackCueDelta", tmp_path, circuit(2500))
    driver = Driver(game, 150)
    driver.lap(2)
    driver.speed = lambda s: 200
    driver.to(0.3)
    game.g.car.wheelsOutside = 4
    driver.wait(0.1)
    game.g.car.wheelsOutside = 0
    driver.to(0.7)
    rows = [[float(v) for v in r.split(";")[1:]] for r in (data(game) / "sectors.csv").read_text("utf-8").splitlines()[1:]]
    assert rows[1][0] == pytest.approx(500 / (150 / 3.6), abs=0.05)  # sector 2: off the track
    assert rows[2][0] == pytest.approx(500 / (200 / 3.6), abs=0.05)


def test_rolling_back_over_a_sector_limit_does_not_restart_the_sector(tmp_path):
    game = Game("TrackCueDelta", tmp_path, circuit(2500))
    driver = Driver(game, 150)
    driver.lap(1)
    driver.to(0.201)
    driver.speed = lambda s: -10
    driver.wait(3)
    driver.speed = lambda s: 150
    driver.to(0.45)
    rows = [[float(v) for v in r.split(";")[1:]] for r in (data(game) / "sectors.csv").read_text("utf-8").splitlines()[1:]]
    assert rows[1][0] > 500 / (150 / 3.6) + 3


def test_delta_sign_and_prediction(tmp_path):
    game = Game("TrackCueDelta", tmp_path, circuit(2500))
    driver = Driver(game, 180)  # 50 s laps
    driver.lap(2)
    for kmh, sign in (200, "-"), (165, "+"):
        driver.speed = lambda s, v=kmh: v
        driver.lap(1)
        reference = best(game)
        driver.to(0.5)
        now, delta, predicted = delta_texts(game)[:3]
        assert delta[0] == sign
        assert seconds(predicted) == pytest.approx(reference + float(delta), abs=0.06)
        elapsed = driver.clock
        assert seconds(now) == pytest.approx(elapsed, abs=0.06)


def test_live_delta_matches_the_final_one(tmp_path):
    game = Game("TrackCueDelta", tmp_path, circuit(2500))
    driver = Driver(game, 180)
    driver.lap(2)
    driver.speed = lambda s: 170
    driver.to(0.9995)
    live = float(delta_texts(game)[1])
    driver.lap(1)
    done = delta_texts(game)
    assert done[2] == "LAST LAP"
    assert float(done[1]) == pytest.approx(live, abs=0.02)


def test_final_delta_uses_the_last_lap_when_there_is_no_best(tmp_path):
    game = Game("TrackCueDelta", tmp_path, circuit(2500))
    driver = Driver(game, 180)
    driver.lap(1)
    driver.valid, driver.cuts = False, 1
    driver.lap(1)
    assert best(game) is None
    assert delta_texts(game)[1] == "--"  # nothing to compare the first lap with
    driver.speed = lambda s: 170
    driver.to(0.9995)
    live = delta_texts(game)[1]
    driver.lap(1)
    assert driver.finished[-1] > driver.finished[-2]
    assert float(delta_texts(game)[1]) == pytest.approx(float(live), abs=0.03)


def test_braking_cue_fills_and_goes_away(tmp_path):
    game = Game("TrackCueDelta", tmp_path, circuit(2500))
    braking = lambda s: (0.0, 0.8) if 0.40 < s < 0.45 else (1.0, 0.0)
    driver = Driver(game, lambda s: 180 - 1600 * max(0, min(0.05, s - 0.40)) if s < 0.7 else 180, pedals=braking)
    driver.lap(2)
    driver.pedals = lambda s: (1.0, 0.0)
    driver.speed = lambda s: 180

    def width() -> float:
        game.draw("windowBrake", 420, 22)
        shapes = game.svg().splitlines()
        return float(shapes[2].split('width="')[1].split('"')[0]) if shapes else 0

    driver.to(0.30)
    assert width() == 0
    driver.to(0.36)
    early = width()
    driver.to(0.39)
    assert 0 < early < width()
    driver.to(0.402)
    assert width() == pytest.approx(410) and "rgba(255,102,92" in game.svg()  # late: red
    driver.pedals = lambda s: (0.0, 0.5)
    driver.step()
    assert width() == 0


def test_statistics_in_history(tmp_path):
    game = Game("TrackCueDelta", tmp_path, circuit(2500))
    driver = Driver(game, 180)
    driver.lap(1)
    driver.to(0.2)
    driver.pedals = lambda s: (0.0, 0.0)
    driver.wait(3)
    driver.pedals = lambda s: (1.0, 0.0)
    driver.to(0.6)
    game.g.car.wheelsOutside = 4
    driver.wait(1)
    game.g.car.wheelsOutside = 0
    driver.lap(1)
    row = history(game)[0]
    assert float(row["coasting_s"]) == pytest.approx(3, abs=0.15)
    assert row["offs"] == "1" and row["slides"] == "0" and row["extra_brake_taps"] == "0"
