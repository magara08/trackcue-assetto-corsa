"""What TrackCue Delta shows and when: windows, buttons to repeat a section, settings."""
import pytest

from harness import Driver, Game
from test_delta_timing import best, circuit, data, delta_texts, history, seconds

SAVE, RETURN = "trackcuedelta/Save point", "trackcuedelta/Return to point"


@pytest.fixture
def drive(tmp_path):
    game = Game("TrackCueDelta", tmp_path, circuit(2500))
    return game, Driver(game, 180)


def click(game: Game, label: str) -> None:
    game.g.CLICK = label
    game.labels()
    game.g.CLICK = None


def number(text: str) -> float:
    return float(text)  # fails for '--'


# ----------------------------------------------------------------- main window


def test_before_the_first_lap(drive):
    game, driver = drive
    driver.wait(0.5)
    assert delta_texts(game)[:5] == ["-:--.-", "--", "-:--.-", "OUT LAP", "PREDICTED"]


def test_result_stays_for_five_seconds(drive):
    game, driver = drive
    driver.lap(2)
    assert delta_texts(game)[2] == "LAST LAP"
    driver.wait(4)
    texts = delta_texts(game)
    assert texts[3] == "LAP" and seconds(texts[0]) == pytest.approx(6, abs=0.11)


def test_sector_result_replaces_the_records_for_three_seconds(drive):
    game, driver = drive
    driver.lap(2)
    driver.speed = lambda s: 170
    driver.to(0.401)
    texts = delta_texts(game)
    assert texts[5] == "Sector 2" and number(texts[6]) > 0.2 and "BEST" not in texts
    driver.wait(3)
    assert "BEST" in delta_texts(game)


def test_no_track_line(tmp_path):
    game = Game("TrackCueDelta", tmp_path)
    for _ in range(5):
        game.frame(0.02, speedKmh=100)
    assert "NO TRACK LINE" in delta_texts(game)
    game.draw("windowBrake", 420, 22), game.draw("windowSectors", 300, 374), game.labels()
    assert not (tmp_path / "TrackCueDelta").exists()


def test_everything_hides_during_replays(drive):
    game, driver = drive
    click(game, "Keep the sector table visible while driving")
    driver.pedals = lambda s: (0.0, 0.8) if 0.4 < s < 0.45 else (1.0, 0.0)
    driver.lap(2)
    driver.pedals = lambda s: (1.0, 0.0)
    driver.to(0.395)
    windows = ("windowDelta", 420, 104), ("windowBrake", 420, 22), ("windowSectors", 300, 374)
    for window in windows:
        game.draw(*window)
        assert game.svg(), window[0]
    game.g.sim.isReplayActive = True
    for window in windows:
        assert game.draw(*window) == [] and game.svg() == "", window[0]
    assert game.labels()
    game.g.sim.isReplayActive = False
    game.draw(*windows[0])
    assert game.svg()


def test_replay_in_the_middle_of_a_lap_does_not_lose_it(drive):
    game, driver = drive
    driver.lap(1)
    driver.to(0.5)
    game.g.sim.isReplayActive = True
    for i in range(20):
        game.frame(0.02, splinePosition=i / 20, lapTimeMs=i)
    game.g.sim.isReplayActive = False
    driver.lap(1)
    assert len(history(game)) == 1 and best(game) == pytest.approx(driver.finished[-1])


def test_sector_table_only_when_standing(drive):
    game, driver = drive
    driver.lap(2)
    assert game.draw("windowSectors", 300, 176) == []
    driver.speed = lambda s: 0
    driver.wait(1.1)
    texts = game.draw("windowSectors", 300, 176)
    assert texts[:3] == ["SECTOR", "LAST", "BEST"] and texts[3] == "Sector 1" and texts[-2] == "IDEAL LAP"
    driver.speed = lambda s: 60
    game.g.car.isInPitlane = True
    driver.wait(1.1)
    assert game.draw("windowSectors", 300, 176)


# ----------------------------------------------------------------- repeating a section


@pytest.mark.parametrize("closed_laps", [2, 3])
def test_first_return_to_point_shows_a_live_delta(drive, closed_laps):
    game, driver = drive
    driver.lap(closed_laps)
    driver.to(0.3)
    game.press(SAVE)
    assert "Point saved" in delta_texts(game)
    driver.speed = lambda s: 160
    driver.to(0.4)
    game.press(RETURN)
    driver.load_state(0.3)
    texts = delta_texts(game)
    assert texts[3] == "LAP" and abs(number(texts[1])) < 0.1
    driver.to(0.4)
    texts = delta_texts(game)
    assert texts[3] == "LAP" and texts[0] == "-:--.-"
    assert number(texts[1]) == pytest.approx(250 / (160 / 3.6) - 250 / (180 / 3.6), abs=0.05)
    game.press(RETURN)  # and again
    driver.load_state(0.3)
    assert abs(number(delta_texts(game)[1])) < 0.1
    laps = len(history(game))
    driver.lap(1)
    assert len(history(game)) == laps, "a repeated section is not a lap"
    driver.lap(1)
    assert len(history(game)) == laps + 1


def test_return_across_the_line(drive):
    """Saved before the line, used after it: the lap in between was never completed."""
    game, driver = drive
    driver.lap(2)
    laps = len(history(game))
    driver.to(0.95)
    laps_before = len(driver.finished)
    game.press(SAVE)
    driver.to(0.02)
    driver.wait(1)
    assert len(driver.finished) == laps_before + 1 and len(history(game)) == laps + 1
    game.press(RETURN)
    driver.load_state(0.95)
    assert delta_texts(game)[2] == "LAST LAP" or delta_texts(game)[3] == "LAP"
    driver.lap(1)
    assert len(history(game)) == laps + 1


def test_other_jumps_are_an_out_lap(drive):
    game, driver = drive
    driver.lap(2)
    driver.to(0.3)
    game.press(SAVE)
    driver.wait(3)
    game.press(RETURN)
    driver.load_state(0.3)
    driver.wait(2)
    driver.teleport(0.9)
    driver.wait(0.1)
    assert delta_texts(game)[3] == "OUT LAP" and delta_texts(game)[1] == "--"


def test_answers_of_the_buttons(drive):
    game, driver = drive
    driver.wait(0.1)
    game.press(RETURN)
    assert "No point saved" in delta_texts(game)
    game.g.PY.save_error = "no"
    game.press(SAVE)
    assert "Point not saved" in delta_texts(game)
    game.g.PY.save_error = None
    game.press(SAVE)
    game.g.PY.can_load = False
    game.press(RETURN)
    assert "Practice only" in delta_texts(game)


def test_refused_return_keeps_the_lap(drive):
    game, driver = drive
    driver.lap(1)
    game.press(SAVE)
    driver.to(0.5)
    game.g.PY.can_load = False
    game.press(RETURN)
    driver.lap(1)
    assert len(history(game)) == 1


# ----------------------------------------------------------------- settings


def test_delta_only_at_the_end_of_each_sector(drive):
    game, driver = drive
    click(game, "Live delta (off: only at the end of each sector)")
    driver.lap(2)
    driver.speed = lambda s: 170
    driver.to(0.999)
    driver.lap(1)
    driver.to(0.15)
    driver.wait(1)
    assert delta_texts(game)[1] == "--"
    driver.to(0.201)
    held = number(delta_texts(game)[1])
    driver.speed = lambda s: 100
    driver.to(0.39)
    assert number(delta_texts(game)[1]) == held
    driver.to(0.401)
    assert number(delta_texts(game)[1]) > held + 5


def test_records_and_sector_results_can_be_hidden(drive):
    game, driver = drive
    click(game, "Best and ideal lap")
    driver.lap(2)
    driver.to(0.4005)
    assert delta_texts(game)[5] == "Sector 2"
    click(game, "Show each sector result for 3 seconds")
    assert len(delta_texts(game)) == 5


def test_settings_have_no_status_line_when_all_is_well(drive):
    game, driver = drive
    before = game.labels()
    driver.lap(2)
    assert game.labels() == before


@pytest.mark.parametrize("w, h", [(420, 104), (840, 208), (210, 300)])
def test_windows_scale(drive, w, h):
    game, driver = drive
    driver.lap(1)
    driver.to(0.5)
    game.draw("windowDelta", w, h)
    first = game.svg().splitlines()[0]
    assert f'width="{420 * min(w / 420, h / 104):.1f}"' in first


def test_statistics_do_not_change_the_files_of_another_layout(tmp_path):
    """Every layout has a folder of its own."""
    for layout in "", "short":
        game = Game("TrackCueDelta", tmp_path, circuit(1500), layout=layout)
        Driver(game, 150).lap(2)
    assert sorted(p.name for p in (tmp_path / "TrackCueDelta").iterdir()) == ["test_car__test_track", "test_car__test_track__short"]
    assert data(game).is_dir()
