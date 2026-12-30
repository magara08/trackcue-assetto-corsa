# How corners and routes work

Technical notes on TrackCue Notes (`apps/lua/TrackCueNotes`) and on `routes.lua`, which both apps share.

- [Finding corners](#finding-corners)
- [Choosing the note](#choosing-the-note)
- [Road networks (experimental)](#road-networks-experimental)
- [Limitations](#limitations)

## Finding corners

`corners.lua` gets a list of points along the road and returns its corners. It knows nothing else: no speeds, no width, no laps. The points come from the line that AI cars follow, taken every 4 m or so, or from a route file.

Everything is in metres and degrees. Coordinates are those of the game world seen from above, X and Z. With the car facing +Z, its right is towards −X.

1. **Even spacing.** The line is resampled every 3 m. On a loop the spacing is adjusted slightly so that a whole number of points fits.
2. **Curvature.** At each point, the heading of the previous 6 m is compared with that of the next 6 m. The change divided by the distance is the curvature (1/radius), positive to the right. It is then smoothed: half the point itself and a quarter each neighbour.
3. **Bends.** A bend is a stretch that keeps turning to the same side with a radius under 300 m. Up to 18 m of straight in the middle do not end it, so a corner that opens and tightens again is one. Turning to the other side always does, so a chicane is two.
4. **Filter.** Bends that turn less than 15° in total are dropped.
5. **Severity.** It depends only on the radius of the tightest point:

| Severity | Radius | |
|---|---|---|
| 1 | under 25 m | slowest corners |
| 2 | 25 to 40 m | |
| 3 | 40 to 65 m | |
| 4 | 65 to 100 m | |
| 5 | 100 to 160 m | |
| 6 | 160 to 300 m | fastest corners |

On a loop the search starts on a straight, wherever the finish line is, so a corner across the line is found whole. Its `exit`, and maybe its `tightest` point, are then past the length of the track.

## Choosing the note

`TrackCueNotes.lua` does this in every frame:

1. Works out how far along the road the car is.
2. Takes the next corner. A corner is the next one until its tightest point is behind, so the note stays during the first part of the corner, without the distance. On a loop the first corner follows the last one; on an open road nothing does.
3. Shows it if its entry is closer than the distance covered in the seconds chosen in the settings (6 by default) at the current speed. That distance is never less than 60 m or more than 500 m.
4. Adds the corner after it, smaller, if less than 40 m separate the exit of one from the entry of the other.

The distance is to the entry of the corner. It is rounded to 5 m up to 100 m and to 10 m beyond that, and never reads less than 5 m.

There is no note in the main menu, in replays, more than 40 m from the line, or when facing the wrong way. Tracks without a line, or shorter than 100 m, have no notes at all, and the settings window says so.

`hud.lua` only draws. One thing to know before touching the arrows: the game does not draw triangles whose corners go anticlockwise on screen. A mirrored arrow has to swap two of them.

## Road networks (experimental)

> **Experimental.** The file format, and everything else in this section, may change in any version. Do not build tools that depend on it yet.

Some maps are not a circuit but a network of roads, without a line for the AI. For those, both apps can read a file with the routes people drive, which **you have to provide**. TrackCue does not include or download any: route data belongs to whoever made the map or the file.

The file goes in `Documents/Assetto Corsa/TrackCueDelta/routes/`, also for TrackCue Notes, and is called like the folder of the track: `<track id>.csv`. The only exception is hard-coded in `routes.key()`: every track whose id starts with `shuto_revival_project` uses `shuto_revival_project.csv`, because versions of that map have different ids.

If the file exists and is usable, the track line is not used. If it is wrong, it is ignored completely: the apps behave as if it did not exist, and TrackCue Notes says so in its settings.

### File format

Plain UTF-8 text, one item per line, fields separated by `;`, a dot for decimals. Windows and Unix line endings both work. This is a small loop of 240 m around a block, with a junction at the second corner:

```text
SRP1
0;0;0
0;0;30
0;0;60
-30;0;60
-60;0;60
-60;0;30
-60;0;0
-30;0;0
R;Around the block;1;1;240;1-8,1-1
S;North side;120
S;South side;240
F;120;R;Station
D;Around the block
```

| Line | Fields | Meaning |
|---|---|---|
| `SRP1` | | Always the first line. |
| `x;height;z` | metres | A node: a point of the road in world coordinates. Nodes are numbered from 1 in the order they appear. The height may be empty. |
| `R` | name; loop; official; length; nodes | A route. `loop` and `official` are 0 or 1. Its nodes are ranges, in driving order: `1-8,1-1` is from 1 to 8 and then 1 again. The length is informative; the apps measure it themselves. |
| `S` | name; metres | A sector of the route above, by the distance from the beginning of the route to its end. |
| `F` | metres; side; name | A junction of the route above. The side, `L` or `R`, is the one to take to **stay** on the route. |
| `D` | name | Optional. The route to show when nothing else decides. |

The file is used whole or not at all. It is rejected when:

- a line is none of the above, or a number is missing, not a number or beyond ±1,000,000;
- a route comes before its nodes, or two consecutive nodes of a route are more than 35 m apart (about 10 m is best);
- a loop is under 100 m, or its two ends are more than 50 m apart (repeating the first node at the end is the usual way to close it);
- an open route is under 500 m;
- the sectors are not in order, there are none, or the last one does not end within 50 m of the end of the route;
- on an open route, a sector ends before the clock starts, or any but the last ends after the clock stops (see below);
- a junction is past the end of its route;
- there are no routes, two have exactly the same name, or `D` names a route that does not exist.

A file cut exactly between two lines near its end may still be valid; nothing in the format tells it apart.

### Start and finish

A loop starts and finishes at its first node. On an open route the clock starts 250 m after the first node and stops 150 m before the last one, to leave some room at both ends.

### Knowing which route the car is on

Several routes can share a road, so all of them are followed at the same time. Five times per second, a route is joined if

- the car is within 18 m to the side and 5 m in height of it (without heights, only the first is checked), and
- it faces within 60° of its direction, and
- on an open route, there are more than 200 m left to the finish.

A route is left when the car has been out of those 18 m or 5 m for 1.5 s, is over 60 m away, has faced elsewhere for 8 s (enough to recover from a spin) or teleports. TrackCue Notes does not wait: the note goes as soon as the car leaves the line or faces elsewhere.

Among the routes the car is on, the one shown is the one followed for longest. Official routes and those with laps count as further along, and another route has to be clearly better to take over, so that it does not flicker. In TrackCue Delta you can also fix one route; TrackCue Notes follows that choice while the car is on that route.

Junctions are announced from 250 m, or earlier at high speed. If a corner comes before the junction, the corner is shown.

## Limitations

- **Severity is only geometry.** It ignores camber, gradient, grip, the car and the speed you arrive at. It is not a gear.
- **It is the radius of the AI line**, not of the road, so it depends on who drew that line. An uneven one makes fast corners read slower than they are: with random errors of 5 cm per point, a radius of 200 m reads as about 110 to 150 m. Straights are not affected until errors of around half a metre.
- **The radius comes out slightly small**: around 5 % with points every 4 m and up to 25 % with nodes every 10 m, as in route files. A corner just above a limit may get the severity below.
- **A long corner is one note**, with the severity of its tightest point. After that point the note moves on to the next corner.
- An open track whose two ends are less than 40 m apart is taken for a loop.
- Road networks have only been used with one map.
