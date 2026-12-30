# How TrackCue Delta works

Technical notes on `apps/lua/TrackCueDelta`. Routes and `routes.lua` are described in [notes-and-routes.md](notes-and-routes.md).

- [Files of the app](#files-of-the-app)
- [One frame](#one-frame)
- [Units and positions](#units-and-positions)
- [Laps](#laps)
- [Learning the layout](#learning-the-layout)
- [Saved files](#saved-files)
- [Design rules](#design-rules)
- [Tests](#tests)

## Files of the app

| File | Does | Uses the game's API |
|---|---|---|
| `TrackCueDelta.lua` | Entry point. Opens sessions, reads the car, decides when a lap is closed, reacts to jumps and buttons | yes |
| `timing.lua` | Lap clock, delta, sectors, braking points, and lap files to and from text | no |
| `stats.lua` | Driving statistics for the history | no |
| `track.lua` | Timed stretch and sectors of a layout; learns where the game starts and stops its clock | only sector names |
| `routes.lua` | Routes on road networks (experimental). Identical in both apps | no |
| `storage.lua` | Reads and writes files, keeps what could not be written | files only |
| `hud.lua` | Draws the four windows | drawing only |

A **session** is one car on one timed stretch: a timer, its settings and its files. A circuit has one. A road network has one for each route, and one of them is on screen.

`timing.lua`, `stats.lua` and the learner in `track.lua` only see numbers passed to them, so they can be tested without the game.

## One frame

`script.update(dt)` does this, in this order:

1. In a replay, a pause or the main menu: saves a finished lap that is still waiting, and stops there.
2. Copies the car state into `sample`. It is one table that is reused, to avoid creating garbage in every frame.
3. Lets the learner look at the game's lap clock and lap count. If start or finish turn out to be elsewhere, opens a session for the new stretch.
4. Notes what the game says about the last lap.
5. Calls `timer:step(sample)`, which adds the distance covered since the last frame. That distance can include reference points, sector limits, the finish and the start; the time of each one is interpolated within the frame, so the frame rate does not change the result.
6. Saves the finished lap once the game has confirmed it.

On a road network, `routes.lua` gives the position on every route the car is on, and steps 5 and 6 are repeated for each. Steps 3 and 4 do not apply: the game does not time those routes.

The windows are drawn separately. `hud.lua` reads the same state and only changes options.

## Units and positions

- Time in seconds, distance in metres, speed in km/h, pedals from 0 to 1, steering in degrees at the wheel. Lap clocks of the game, in milliseconds, are converted when they are read.
- **Track position**: from 0 to 1 along the line of the track, as the game gives it.
- **Timer position**: (track position − track position of the finish) mod 1. The finish is always 1, which is also 0.
- `s0` is the timer position of the start. On a circuit it is 0. On a layout whose clock starts elsewhere, nothing is timed between 0 and `s0`.
- `off` is the track position of the finish.
- A reference lap has one **point** every 0.0005 (0.05 % of the track), from `s0` on: 2001 points on a circuit.
- Delta = time now − time of the reference lap at the same position. Negative is faster.
- Prediction = time of the reference lap + delta.

The reference is the best lap, or the last one while there is no best.

## Laps

**Clock.** The timer adds up `dt`. After the first second, if the lap clock of the game agrees within 0.5 s, it follows that one. On the finish the game's clock has already gone back to 0, so the last frame of the lap is added from `dt`.

**Confirmation.** A finished lap waits 0.5 s for the game to have its own result. If both times are within 0.6 s, the one of the game is used. The game's line can be some metres away from ours (see the tolerance in *Learning the layout*), so the wait can be up to 3 s. On a circuit, if by then the game has not counted a lap, the lap is saved but cannot be the best one. If its time disagrees, for example after rolling back over the line, the lap is saved as not valid.

**Validity.** A lap counts when `isLastLapValid` is true **or** `lastLapCutsCount` is 0. The `valid` argument of `ac.onLapCompleted` is not used: on CSP 0.2.11 it was seen to be true for a lap with one cut. A lap in which the game drove the car at any moment (`isAIControlled`) never counts, and its sectors do not either, including those closed before.

**Jumps.** A restart, a return to the pits and a teleport all end the lap in progress. The game reports them with `ac.onCarJumped` and `ac.onSessionStart`, but the car can still show its old position in that frame. The timer therefore skips one frame and then joins the lap wherever the car is, as a **partial** lap: it has a delta but is never saved. A lap finished right before the jump is saved first, with what the game said about it in the last frame driven, because a restart clears the cuts.

Without an event, moving backwards more than 30 m in a frame, or forwards more than a car at 130 m/s could, is a jump too. The second limit grows with `dt`, so a stutter does not cost a lap.

**Repeating a section.** Returning to a saved point is a jump that the driver asked for. The lap is partial as well, but the delta is shown from there. The game sends the event twice, in that frame and in the next one, and does not reset its lap clock.

**Sectors.** Four wheels off the track at any moment keep a sector from being a best one. Rolling back over a sector limit does not start the sector again.

**Braking cue.** `buildBrakeZones` finds the stretches of the reference lap with the brake on for more than 0.2 s and a peak above 30 %. The cue shows the distance to the next one, brought forward if the car is faster than it was then, assuming 8 m/s² of braking.

## Learning the layout

The game does not say where a layout starts and stops its clock. `track.learner` finds out:

- the lap clock starting again gives the start,
- the lap count going up gives the finish.

Both are corrected by the distance covered since then. Points closer than 25 m, or 0.2 % of the track if that is more, are the same point. The first whole lap confirms the layout; after that, a different point has to show up twice in a row before it is believed.

Start and finish are rounded to 5 decimals **before** they are used, because that is how they are saved. Otherwise the next session could expect a different number of points and reject the best lap.

When the layout changes, the laps saved so far belong to another stretch. Their files are renamed, never deleted or overwritten: `best_old_layout.csv`, then `best_old_layout_2.csv` and so on. The lap just driven is copied to the new session when it covered the whole stretch.

The table `KNOWN_LAYOUTS` has hand-made sectors for `ks_nordschleife` / `ae nordtouristbtgb`, a community layout that is not part of the game. Nothing is learned there.

**Known limit.** On a point-to-point track whose timing lines are within that tolerance of both ends of the AI line, the layout looks like a circuit and the car never goes past its end, so no lap is saved.

## Saved files

Everything is under `Documents/Assetto Corsa/TrackCueDelta/`:

```
<car>__<track>[__<layout>]/    best.csv  last.csv  sectors.csv  history.csv  layout.csv
<car>__<track>__<route>/       the same without layout.csv
routes/<track>.csv             provided by the user, only read
```

The folder of a route is its name in lower case, with everything but ASCII letters and digits turned into `_`. When the name has characters beyond the Latin alphabet, or another route already has that folder, a number made from the name is added.

All files are UTF-8 text with `;` between fields and a dot for decimals. Windows line endings are accepted. The examples below are invented.

### best.csv and last.csv

```
TCD1;83.412;2001;1.20;0;1;0;0;12
0.000;141.0;1.00;0.00;3
0.041;141.6;1.00;0.00;3
0.082;142.1;1.00;0.00;4
...
```

First line: `TCD1` (type and version of the file), lap time, number of points, then the statistics: seconds coasting, throttle stabs, extra brake taps, slides, times off the track and brake drop on downshifts in %.

Then one line for each point: seconds since the start, km/h, throttle, brake, gear.

A file with any error, or with another number of points than the layout needs, is not used at all.

### sectors.csv

```
sector;best;last
Sector 1;27.310;27.655
Old Bridge;30.027;30.027
Sector 3;25.904;0.000
```

0 means that there is no time yet. Reading stops at the first name that is not the expected one.

### history.csv

```
date;time;valid;coasting_s;throttle_stabs;extra_brake_taps;slides;offs;Sector 1;Old Bridge;Sector 3;brake_drop_on_downshift_pct
2026-01-15 21:04;83.412;1;1.2;0;1;0;0;27.310;30.198;25.904;12
```

One line for each complete lap, added at the end. The app only counts these lines; it never uses their contents.

### layout.csv

```
0.10250;0.81000;1
```

Track position of the start, of the finish, and whether a whole lap has confirmed them.

### When a file cannot be read or written

- What could not be written stays in memory. It is tried again with the next lap or sector and when the app closes.
- A file that exists but cannot be read, for example because another program has it open, is not replaced. Once it can be read, its laps are taken into account before anything is written.
- While `layout.csv` exists but cannot be read, nothing is timed and the file is tried again every second. Guessing the layout would set the saved laps aside.
- A `best.csv` that can be read but makes no sense is renamed to `best_damaged.csv` before a new best lap is written.
- The settings window shows one line while there is anything pending. The other windows never mention it.

`io.createDir` also returns false when the folder exists, so only the result of `io.save` says whether something worked.

## Design rules

- **Nothing to read while driving**: numbers, colours and a few fixed labels. No advice, sentences or errors. Problems only appear in the settings window.
- **Nothing is lost**: laps are never deleted, and a file is only replaced by a newer version of itself.
- **Nothing leaves the PC**: no network access.
- **No doubtful records**: when the app and the game disagree about a lap, it is saved but it is not a best lap.
- Drawing does not change the timing, and timing does not know about windows or files.
- The code that runs in every frame creates as few tables as possible.
- `require` only names files in the folder of the app. The game finds them there.

## Tests

`tests/test_delta_*.py` run the real app in LuaJIT with invented tracks (see `tests/harness.py`):

| File | Covers |
|---|---|
| `test_delta_timing.py` | Which laps are saved, jumps, validity, sectors, delta, prediction, braking cue |
| `test_delta_layouts.py` | Learning start and finish, laps of older layouts |
| `test_delta_files.py` | Damaged files, files that cannot be read or written, leaving right after a lap |
| `test_delta_review.py` | Cases found in review: doubtful laps, unreadable layout, damaged best lap |
| `test_delta_hud.py` | What each window shows, repeating a section, settings |
| `test_delta_routes.py` | Road networks |
