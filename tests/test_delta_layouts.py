"""TrackCue Delta where the clock starts and stops in different places: learning the layout and keeping old laps."""
import pytest

from harness import Driver, Game, OpenDriver
from test_delta_timing import best, circuit, data, delta_texts, history, times

LENGTH = 3000


def play(tmp_path, length=LENGTH, **kwargs) -> Game:
    return Game("TrackCueDelta", tmp_path, circuit(length), **kwargs)


def layout(game: Game) -> list[float]:
    return [float(v) for v in (data(game) / "layout.csv").read_text("utf-8").split(";")]


def test_open_layout_is_learned_on_the_first_lap(tmp_path):
    game = play(tmp_path)
    driver = OpenDriver(game, 180, begin=0.1, end=0.8)
    driver.lap(1)
    assert times(game) == pytest.approx(driver.finished, abs=0.002)
    start, finish, sure = layout(game)
    assert (start, finish, sure) == (pytest.approx(0.1, abs=0.001), pytest.approx(0.8, abs=0.001), 1)
    driver.lap(2)
    assert times(game) == pytest.approx(driver.finished, abs=0.002)


@pytest.mark.parametrize("length, kmh, fps", [(1100, 150, 30), (700, 200, 20), (3000, 300, 12)])
@pytest.mark.parametrize("begin, end", [(0.1, 0.8), (0.3, 0.95), (0.7, 0.99)])
def test_open_layout_drops_no_lap(tmp_path, length, kmh, fps, begin, end):
    game = play(tmp_path, length)
    driver = OpenDriver(game, kmh, begin=begin, end=end, fps=fps)
    driver.lap(6)
    assert times(game) == pytest.approx(driver.finished, abs=0.002)


@pytest.mark.parametrize("line", [0.05, 0.5, 0.97])
def test_circuit_whose_line_is_elsewhere_on_the_track(tmp_path, line):
    """The game counts laps at `line` instead of position 0."""
    game = play(tmp_path, 1100)
    driver = Driver(game, 150, fps=30)
    real_frame = game.frame
    game.frame = lambda dt, **car: real_frame(dt, **{**car, "splinePosition": (car["splinePosition"] + line) % 1})
    driver.lap(6)
    assert times(game) == pytest.approx(driver.finished[1:], abs=0.002)
    assert best(game) is not None


@pytest.mark.parametrize("begin", [0.123456, 0.2000049, 0.33335, 0.41235, 0.5])
def test_best_lap_survives_a_new_session_after_learning(tmp_path, begin):
    game = play(tmp_path)
    driver = OpenDriver(game, 171.3, begin=begin, end=begin + 0.4 + 0.00005, fps=47)
    driver.lap(2)
    driver.wait(4)
    texts = delta_texts(game)
    expected = texts[texts.index("BEST") + 1]
    assert expected != "-:--.---"
    texts = delta_texts(play(tmp_path))
    assert texts[texts.index("BEST") + 1] == expected


def test_every_learned_start_keeps_the_number_of_points(tmp_path):
    """What is used right after learning must be exactly what is read back from the file next time."""
    game = play(tmp_path)
    check = game.lua.eval("""function(count)
      local track, timing = require('track'), require('timing')
      local bad = 0
      for i = 1, count do
        local a, b = (i * 0.0123456789) % 1, (i * 0.0456789123 + 0.3) % 1
        local learner = track.learner(3000)
        learner.start, learner.finish = track.round(a), track.round(b)
        local saved = string.format('%.5f;%.5f', learner.start, learner.finish)
        local x, y = saved:match('(.+);(.+)')
        local now = timing.new(track.get('t', '', 3000, learner.start, learner.finish))
        local later = timing.new(track.get('t', '', 3000, tonumber(x), tonumber(y)))
        if now.pointCount ~= later.pointCount then bad = bad + 1 end
      end
      return bad
    end""")
    assert check(400) == 0


def test_start_on_a_reference_point_can_be_completed(tmp_path):
    """With s0 a multiple of 0.0005 the last reference point sits exactly on the finish."""
    folder = tmp_path / "TrackCueDelta/test_car__test_track"
    folder.mkdir(parents=True)
    for i in range(1, 12):
        begin = round(0.0835 + i * 0.0005, 5)
        (folder / "layout.csv").write_text(f"{begin:.5f};0.00000;1", "utf-8")
        game = play(tmp_path)
        driver = OpenDriver(game, 180, begin=begin, end=0.999999)
        before = len(history(game))
        driver.lap(1)
        assert len(history(game)) == before + 1, begin
        for name in "best.csv", "last.csv", "sectors.csv":
            (folder / name).unlink(missing_ok=True)


def relearn(game: Game, begin: float, end: float) -> OpenDriver:
    """A learned layout only changes after the new points show up twice in a row."""
    driver = OpenDriver(game, 200, begin=begin, end=end, fps=30)
    driver.lap(3)
    return driver


def test_old_laps_are_set_aside_and_never_overwritten(tmp_path):
    seen: dict[str, str] = {}
    for n, (begin, end) in enumerate([(0.1, 0.8), (0.2, 0.7), (0.3, 0.9), (0.15, 0.6)]):
        game = play(tmp_path)
        relearn(game, begin, end)
        files = {p.name: p.read_text("utf-8") for p in data(game).iterdir() if "_old_layout" in p.name}
        for name, text in seen.items():
            assert files.get(name) == text, f"{name} changed after layout {n}"
        seen = files
    histories = [n for n in seen if n.startswith("history")]
    assert len(histories) >= 3 and "history_old_layout.csv" in histories


def test_old_laps_that_cannot_be_moved_are_not_mixed_with_new_ones(tmp_path):
    game = play(tmp_path)
    relearn(game, 0.1, 0.8)
    old = (data(game) / "history.csv").read_text("utf-8")
    game = play(tmp_path)
    game.unwritable.add("history.csv")
    driver = relearn(game, 0.2, 0.7)
    assert (data(game) / "history.csv").read_text("utf-8") == old
    assert any("could not be" in label for label in game.labels())
    game.unwritable.clear()
    driver.lap(1)
    assert (data(game) / "history_old_layout.csv").read_text("utf-8").startswith(old)
    assert times(game)[-1] == pytest.approx(driver.finished[-1], abs=0.002)
    assert not any("could not be" in label for label in game.labels())
    texts = delta_texts(play(tmp_path))
    assert texts[texts.index("BEST") + 1] != "-:--.---"


def test_restart_does_not_teach_a_wrong_start(tmp_path):
    game = play(tmp_path)
    driver = Driver(game, 120)
    driver.to(0.4)
    driver.restart(0.5)  # at speed, as in a rolling start
    driver.to(0.9)
    driver.lap(2)
    assert layout(game)[:2] == [0, 0]
    assert len(history(game)) == 1


def test_hand_made_sectors_of_a_known_layout(tmp_path):
    game = play(tmp_path, 20000, track_id="ks_nordschleife", layout="ae nordtouristbtgb")
    driver = OpenDriver(game, 290, begin=0.0837, end=0.999999, fps=30)
    driver.lap(1)
    folder = tmp_path / "TrackCueDelta/test_car__ks_nordschleife__ae nordtouristbtgb"
    head = (folder / "history.csv").read_text("utf-8").split("\n")[0]
    assert ";T13;Hatzenbach;" in head and not (folder / "layout.csv").exists()


def test_sector_names_come_from_the_track(tmp_path):
    names = lambda s: "Esses" if s < 1 / 3 else "KM 1" if s < 2 / 3 else "長いストレートの名前です"
    game = play(tmp_path, 1500, sector_name=names)
    Driver(game, 180).lap(2)
    rows = (data(game) / "sectors.csv").read_text("utf-8").splitlines()[1:]
    assert [r.split(";")[0] for r in rows] == ["Esses", "Sector 2", "長いストレ"]
    texts = delta_texts(play(tmp_path, 1500, sector_name=names))
    assert texts[texts.index("IDEAL") + 1] != "-:--.---"
