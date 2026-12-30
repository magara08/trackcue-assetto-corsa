"""TrackCue Delta and its files: damaged data, files in use by another program, laps finished right before leaving."""
import pytest

from harness import Driver, Game
from test_delta_timing import best, circuit, data, delta_texts, history, times

LENGTH = 1100
PROBLEM = "could not be"  # part of the only status line of the settings window


def play(tmp_path, **kwargs) -> Game:
    return Game("TrackCueDelta", tmp_path, circuit(LENGTH), **kwargs)


def problem(game: Game) -> bool:
    return any(PROBLEM in label for label in game.labels())


def draw_everything(game: Game) -> None:
    for window, w, h in ("windowDelta", 420, 104), ("windowBrake", 420, 22), ("windowSectors", 300, 374):
        game.draw(window, w, h)
    game.labels()


@pytest.fixture
def driven(tmp_path):
    """A folder with the files of two laps."""
    game = play(tmp_path)
    Driver(game, 120).lap(3)
    assert sorted(p.name for p in data(game).iterdir()) == ["best.csv", "history.csv", "last.csv", "layout.csv", "sectors.csv"]
    return tmp_path


def test_best_lap_and_sectors_survive_a_new_session(driven):
    game = play(driven)
    texts = delta_texts(game)
    assert texts[texts.index("BEST") + 1] == texts[texts.index("IDEAL") + 1] == "0:32.997"
    driver = Driver(game, 100)
    driver.lap(2)
    assert best(game) == pytest.approx(33, abs=0.01) and len(history(game)) == 3
    assert float(delta_texts(game)[1]) == pytest.approx(6.6, abs=0.02)


def test_lap_files_have_one_header(driven):
    for name in "best.csv", "last.csv":
        head = (driven / "TrackCueDelta/test_car__test_track" / name).read_text("utf-8").split("\n")[0].split(";")
        assert head[0] == "TCD1" and head[2] == "2001" and len(head) == 9


@pytest.mark.parametrize("old", ["AD1", "IV1", "TCD2", "tcd1", "TCD1x"])
def test_other_headers_are_not_read(driven, old):
    file = driven / "TrackCueDelta/test_car__test_track/best.csv"
    file.write_text(file.read_text("utf-8").replace("TCD1", old, 1), "utf-8", newline="\n")
    texts = delta_texts(play(driven))
    assert texts[texts.index("BEST") + 1] == "-:--.---"


# ----------------------------------------------------------------- damaged files


def spoil_number(text: str) -> str:
    lines = text.split("\n")
    i = max(0, len(lines) - 2)
    lines[i] = lines[i].replace(lines[i].split(";")[1], "1.2.3", 1)
    return "\n".join(lines)


DAMAGE = {
    "empty": lambda t: "",
    "blank": lambda t: "\n\n",
    "garbage": lambda t: "\0\1\2;;;\nxx",
    "header only": lambda t: t.split("\n")[0],
    "bad header": lambda t: "\n".join(["TCD1;1.2.3;2001;..;.;;x", *t.split("\n")[1:]]),
    "short header": lambda t: "\n".join(["TCD1;30.0;2001", *t.split("\n")[1:]]),
    "no header": lambda t: "\n".join(t.split("\n")[1:]),
    "header twice": lambda t: t.split("\n")[0] + "\n" + t,
    "wrong count": lambda t: t.replace(";2001;", ";12;"),
    "bad number": spoil_number,
    "nan": lambda t: t.replace(t.split("\n")[-1].split(";")[1], "nan"),
    "truncated line": lambda t: t[: len(t) * 2 // 3],
    "truncated at a line": lambda t: "\n".join(t.split("\n")[:-2]),
    "too long": lambda t: t + "\n" + t.split("\n")[-1],
    "all dots": lambda t: "".join("." if ch.isdigit() else ch for ch in t),
    "comma decimals": lambda t: t.replace(".", ","),
}


@pytest.mark.parametrize("kind", DAMAGE)
@pytest.mark.parametrize("name", ["best", "last", "sectors", "layout", "history"])
def test_damaged_file_never_breaks_the_app(driven, name, kind):
    file = driven / f"TrackCueDelta/test_car__test_track/{name}.csv"
    file.write_bytes(DAMAGE[kind](file.read_text("utf-8")).encode())
    game = play(driven)
    draw_everything(game)
    driver = Driver(game, 110, fps=30, pedals=lambda s: (0.0, 0.8) if 0.4 < s < 0.45 else (1.0, 0.0))
    for s in 0.42, 0.99, 0.42:
        driver.to(s)
        draw_everything(game)
    driver.lap(1)
    draw_everything(game)
    assert best(game) is not None
    assert history(game)[-1]


@pytest.mark.parametrize("name", ["best", "last", "sectors", "layout", "history"])
def test_windows_line_endings_are_fine(driven, name):
    file = driven / f"TrackCueDelta/test_car__test_track/{name}.csv"
    file.write_bytes(file.read_bytes().replace(b"\n", b"\r\n") + b"\r\n")
    game = play(driven)
    texts = delta_texts(game)
    assert texts[texts.index("BEST") + 1] == texts[texts.index("IDEAL") + 1] == "0:32.997"
    Driver(game, 100).lap(2)
    assert len(history(game)) == 3 and "" not in (data(game) / "history.csv").read_text("utf-8").splitlines()


# ----------------------------------------------------------------- files that cannot be read or written


def test_unreadable_history_is_never_replaced(driven):
    file = driven / "TrackCueDelta/test_car__test_track/history.csv"
    before = file.read_text("utf-8")
    game = play(driven)
    game.unreadable.add("history.csv")
    driver = Driver(game, 120)
    driver.lap(3)
    assert file.read_text("utf-8") == before and problem(game)
    game.unreadable.clear()
    driver.lap(1)
    assert file.read_text("utf-8").startswith(before) and len(history(game)) == 5
    assert not problem(game)


def test_history_that_cannot_be_written_is_kept_for_later(tmp_path):
    game = play(tmp_path)
    assert not problem(game)
    driver = Driver(game, 120)
    driver.lap(2)
    game.unwritable.add("history.csv")
    driver.lap(2)
    assert len(history(game)) == 1 and problem(game)
    assert not any(PROBLEM in t for t in delta_texts(game))  # never while driving
    game.unwritable.clear()
    driver.lap(1)
    assert times(game) == pytest.approx(driver.finished[1:], abs=0.002) and not problem(game)


def test_nothing_can_be_written_at_first(tmp_path):
    game = play(tmp_path)
    game.read_only = True
    driver = Driver(game, 120)
    driver.lap(3)
    assert problem(game) and not data(game).exists()
    game.read_only = False
    driver.lap(1)
    assert len(history(game)) == 3 and best(game) is not None and not problem(game)
    assert (data(game) / "layout.csv").is_file()


def test_unsaved_laps_are_written_when_the_game_closes(tmp_path):
    game = play(tmp_path)
    driver = Driver(game, 120)
    game.unwritable |= {"history.csv", "best.csv"}
    driver.lap(3)
    game.unwritable.clear()
    game.g.fire("release")
    assert len(history(game)) == 2 and best(game) is not None


def test_best_lap_that_could_not_be_read_is_not_replaced_by_a_slower_one(driven):
    game = Game.__new__(Game)
    unreadable = {"best.csv", "sectors.csv"}
    load = Game._load
    Game._load = lambda self, f: None if any(f.endswith(n) for n in unreadable) else load(self, f)
    try:
        game.__init__("TrackCueDelta", driven, circuit(LENGTH))
        driver = Driver(game, 100)
        driver.lap(2)
        assert problem(game) and best(game) == pytest.approx(33, abs=0.01)
        unreadable.clear()
        driver.lap(1)
    finally:
        Game._load = load
    assert best(game) == pytest.approx(33, abs=0.01) and not problem(game)
    sectors = (data(game) / "sectors.csv").read_text("utf-8").splitlines()
    assert float(sectors[1].split(";")[1]) == pytest.approx(11, abs=0.05)
    driver.lap(1)
    assert delta_texts(game)[1].startswith("+6.")


# ----------------------------------------------------------------- leaving right after the line


@pytest.mark.parametrize("how", ["isPaused", "isInMainMenu", "isReplayActive", "release", "restart"])
@pytest.mark.parametrize("cuts", [0, 1])
def test_lap_finished_right_before_leaving_is_saved(tmp_path, how, cuts):
    game = play(tmp_path)
    driver = Driver(game, 120)
    driver.lap(2)
    driver.speed = lambda s: 130
    driver.valid, driver.cuts = cuts == 0, cuts
    laps = driver.laps
    while driver.laps == laps:
        driver.step()
    if how == "release":
        game.g.fire("release")
    elif how == "restart":
        driver.restart(0.05)
    else:
        game.g.sim[how] = True
        game.frame(0)
    assert times(game) == pytest.approx(driver.finished[1:], abs=0.002)
    assert history(game)[-1]["valid"] == ("0" if cuts else "1")
    assert best(game) == pytest.approx(driver.finished[1 if cuts else 2], abs=0.002)
