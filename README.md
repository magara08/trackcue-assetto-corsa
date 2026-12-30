# TrackCue: live delta and pace notes for Assetto Corsa

[![Latest release](https://img.shields.io/github/v/release/magara08/trackcue-assetto-corsa)](https://github.com/magara08/trackcue-assetto-corsa/releases/latest)
[![CI](https://github.com/magara08/trackcue-assetto-corsa/actions/workflows/ci.yml/badge.svg)](https://github.com/magara08/trackcue-assetto-corsa/actions/workflows/ci.yml)
[![Licence: MIT](https://img.shields.io/badge/licence-MIT-blue)](LICENSE)

![The delta panel, the braking cue and a pace note over a drawn grey road](docs/images/hero.png)

Two small HUD apps for lapping against the clock in the original **Assetto Corsa** on PC. Use one or both.

- **TrackCue Delta** shows how far ahead or behind your best lap you are, live. It also works on layouts whose start and finish are in different places, such as Nordschleife Tourist.
- **TrackCue Notes** shows the next corner like a rally pace note: direction, severity from 1 to 6 and distance.

**[Download the latest release](https://github.com/magara08/trackcue-assetto-corsa/releases/latest)** · [Website](https://magara08.github.io/trackcue-assetto-corsa/) · [Questions and answers](https://magara08.github.io/trackcue-assetto-corsa/faq/)

The pictures on this page are drawn by the code of the apps with invented times. They are not game screenshots.

## Requirements

- Assetto Corsa on PC. Not Competizione, EVO or Rally.
- [Content Manager](https://acstuff.club/app/) (recommended)
- [Custom Shaders Patch](https://acstuff.club/patch/) 0.2.11 (build 3465) or newer
- A track with an AI line. Most tracks have one.

## Install

With Content Manager:

1. Download `TrackCue-<version>.zip` from the [latest release](https://github.com/magara08/trackcue-assetto-corsa/releases/latest). There is also a zip for each app.
2. Drag the zip onto the Content Manager window, then open the list of pending installations at the top and click Install.
3. Start a session. Restart the game if it was already running.

By hand:

1. Unpack the zip. Inside there is a folder called `apps`.
2. Open the game folder. In Steam, right-click Assetto Corsa, then Manage, then Browse local files.
3. Copy the `apps` folder into it. You should end up with `assettocorsa/apps/lua/TrackCueDelta/manifest.ini` and the same for `TrackCueNotes`.

To update, install the new version over the old one. Your laps are kept in Documents and stay.

## Open the windows

In the car, move the mouse to the right edge of the screen and click the apps in the bar that slides in.

| Window | Where to put it |
| --- | --- |
| TrackCue Delta | Top centre |
| TrackCue Delta: Brake cue | Just below the delta. Optional |
| TrackCue Delta: Sectors | At one side, as it shows when you stop. Optional |
| TrackCue Notes | Beside the delta, or right above the road |

Each app has its own Settings window, listed with the settings of other apps.

## TrackCue Delta

![The delta window ahead, at the end of a sector, behind, and after a new best lap](docs/images/delta-states.png)

- **Left:** the lap in progress. **Centre:** the delta, green when ahead and red when behind. **Right:** the time you will get if you match your best lap from here on.
- **Bar:** the same delta. It is full at two seconds.
- **Bottom:** your best lap and the ideal lap, which is the sum of your best sectors. At the end of a sector its result shows here for three seconds. Violet is a new best.

**The first lap has no delta**, because there is nothing to compare with. After one complete lap there is. The reference is your best valid lap with that car on that layout, or your last complete lap until you have a valid one.

**Open layouts.** On Nordschleife Tourist and similar layouts the clock starts at one point and stops at another. The app learns both from the game's own lap clock while you drive your first lap, and from then on compares only the timed stretch. On that first drive it says `OUT LAP` until you reach the start.

**Braking cue.** It fills during the last three seconds before the point where you braked on your best lap. It turns amber as you get close, and red when it is time to brake and you are still too fast. If you arrive faster than on that lap, all of this happens earlier. It disappears when you brake.

![The braking cue in grey, amber and red](docs/images/brake-cue.png)

**Sectors.** The table shows up when you stop or enter the pits. Layouts are split into sectors of about 500 metres, with at least 3 and at most 14, so on long tracks they are longer. They are named after the track's own sections when it has them.

<img src="docs/images/sectors.png" width="328" height="402" alt="Sector table with last and best times and the ideal lap">

**Repeat a corner.** Press <kbd>Insert</kbd> to store the car as it is and <kbd>Home</kbd> to go back to that moment. The game only allows this in practice without opponents.

### Settings

| Setting | Default | |
| --- | --- | --- |
| Live delta | On | Off: the number only changes at the end of each sector |
| Best and ideal lap | On | Off: hides both times and shortens the panel. Sector results still appear below it |
| Show each sector result for 3 seconds | On | |
| Keep the sector table visible while driving | Off | |
| Background | 0.70 | From 0 (nothing) to 1 (solid) |
| Save point | Insert | Click to choose another key or button |
| Return to point | Home | Click to choose another key or button |

## TrackCue Notes

![A pace note: right 4 in 60 metres, then left 3](docs/images/notes.png)

The arrow bends about as much as the corner. The metres count down to where it starts. A second, smaller arrow appears when another corner follows within 40 metres. On straights the window is empty.

![Notes from 1, a red hairpin, to 6, a green slight bend](docs/images/severity.png)

The number depends on the tightest radius of the corner:

| 1 | 2 | 3 | 4 | 5 | 6 |
| --- | --- | --- | --- | --- | --- |
| under 25 m | 25 to 40 m | 40 to 65 m | 65 to 100 m | 100 to 160 m | 160 m and wider |

Notes are measured on the line that the track carries for its AI cars, so there is nothing to record. They know nothing about crests, camber, grip or your car.

### Settings

| Setting | Default | |
| --- | --- | --- |
| Show … seconds ahead | 6 | From 3 to 10 seconds at your current speed |
| Include fast bends (6) | On | Off: only corners from 1 to 5 |
| Show the next corner too when they are linked | On | The second arrow |
| Background | 0.70 | From 0 (nothing) to 1 (solid) |

If you want a co-driver's voice or want to edit and share notes, try Rally Copilot, the pace notes app in the App Shelf of Custom Shaders Patch.

## What is saved, and where

TrackCue Delta keeps a folder for each combination of car, track and layout in `Documents/Assetto Corsa/TrackCueDelta`:

| File | |
| --- | --- |
| `best.csv` | Your best valid lap |
| `last.csv` | Your last complete lap |
| `sectors.csv` | Best and last time of each sector |
| `history.csv` | One line per complete lap, with sector times and a few driving counts. Values are separated by semicolons |
| `layout.csv` | Where the clock starts and stops |

If the layout changes or a file is damaged, the old one stays there with another name, such as `best_old_layout.csv` or `best_damaged.csv`.

To start again with a car on a track, close the game and delete its folder. TrackCue Notes saves no laps, only its settings.

## Limitations

- Tested only on Custom Shaders Patch 0.2.11.
- VR and triple screens have not been tested.
- On a point-to-point track whose AI line begins and ends right at the timing lines, laps are not saved.
- Without an AI line there is no delta (`NO TRACK LINE`) and there are no notes.
- Road networks such as Shutoko are experimental. They need a route file that you provide. None is included.
- Some leagues may treat the braking cue and the pace notes as driving aids. Ask before you race with them.

## Privacy

The apps have no network access, telemetry or updater. Your laps stay on your PC.

## Uninstall

Close the game and delete `TrackCueDelta` and `TrackCueNotes` from `assettocorsa/apps/lua`. To remove your laps too, delete `Documents/Assetto Corsa/TrackCueDelta`.

## Contributing

[Report a problem or suggest an idea](https://github.com/magara08/trackcue-assetto-corsa/issues/new/choose), or read [how to contribute](CONTRIBUTING.md). Changes are listed in the [changelog](CHANGELOG.md). Please report security problems [in private](SECURITY.md).

## Licence

[MIT](LICENSE)

Developed with AI assistance and tested in game by the maintainer.

Unofficial community project. Not affiliated with or endorsed by Kunos Simulazioni, 505 Games or the Custom Shaders Patch team. All trademarks belong to their owners. No game assets included.
