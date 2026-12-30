-- TrackCue Notes: shows the next corner like a rally pace note, with a severity from 1 (slowest) to 6 (fastest).
-- Notes come from the track's own line (the one the AI drives): nothing to download or record, no internet access.
-- This file decides what to show; corners.lua finds the corners, routes.lua follows road networks and hud.lua draws.
local corners, routes, hud = require('corners'), require('routes'), require('hud')
local sim = ac.getSim()
local options = ac.storage({ ahead = 6, fast = true, linked = true, forks = true, alpha = 0.7 })

local SAMPLE_EVERY = 4 -- metres between the points taken from the track line
local MIN_TRACK = 100 -- metres; anything shorter is not a track, and the length may be 0 when there is no line
local CLOSED_GAP = 40 -- metres between both ends of the line up to which the track counts as a loop
local MIN_REACH, MAX_REACH = 60, 500 -- metres; notes never appear later or earlier than this, whatever the speed
local LINKED_GAP = 40 -- metres between two corners up to which both are shown together
local FORK_REACH = 250 -- metres; forks are announced at least this early
local MAX_OFF_LINE = 40 -- metres from the track line up to which notes are shown

---@class Road
---@field corners Corner[]
---@field slow Corner[] The same without the fastest ones (severity 6).
---@field length number Metres.
---@field closed boolean Whether it is a loop.
---@field distances number[] Metres from the beginning to each of the points the corners were found with.

---@return Road
local function buildRoad(X, Z, closed)
  local list, distances, length = corners.build(X, Z, closed)
  local slow = {}
  for _, c in ipairs(list) do if c.severity < 6 then slow[#slow + 1] = c end end
  return { corners = list, slow = slow, length = length, closed = closed, distances = distances }
end

-- Experimental: on a road network (a map of streets without a single line) notes follow the routes of a file the user
-- provides. TrackCue Delta uses the same file, so it lives in its folder
local documents = ac.getFolder(ac.FolderID.Cfg):gsub('[\\/]+cfg[\\/]*$', '')
local routeFile = io.load(documents .. '/TrackCueDelta/routes/' .. routes.key(ac.getTrackID()) .. '.csv')
local roadNetwork = routes.load(routeFile)
local route ---@type Route?
local routeRoads = {} ---@type table<Route, Road>
local function roadOf(r)
  if not routeRoads[r] then
    local X, Z = {}, {}
    for i, node in ipairs(r.id) do X[i], Z[i] = roadNetwork.X[node], roadNetwork.Z[node] end
    -- closed routes usually repeat the first node at the end
    if r.closed and (X[#X] - X[1]) ^ 2 + (Z[#Z] - Z[1]) ^ 2 < 1 then X[#X], Z[#Z] = nil, nil end
    routeRoads[r] = buildRoad(X, Z, r.closed)
  end
  return routeRoads[r]
end

-- Everywhere else they follow the track line
local trackLength = sim.trackLengthM
local trackRoad ---@type Road?
if not roadNetwork and ac.hasTrackSpline() and trackLength > MIN_TRACK then
  local X, Z, n = {}, {}, math.max(50, math.floor(trackLength / SAMPLE_EVERY))
  for i = 1, n do
    local p = ac.trackProgressToWorldCoordinate((i - 1) / n)
    X[i], Z[i] = p.x, p.z
  end
  trackRoad = buildRoad(X, Z, math.sqrt((X[1] - X[n]) ^ 2 + (Z[1] - Z[n]) ^ 2) < CLOSED_GAP)
end

local note = {} ---@type Note

local function reachAt(speedKmh) return math.max(MIN_REACH, math.min(MAX_REACH, speedKmh / 3.6 * options.ahead)) end

local function showCorner(road, distance, reach)
  local corner, left, after, gap = corners.next(options.fast and road.corners or road.slow, distance, road.length, road.closed)
  if not corner or left >= reach then return end
  note.corner, note.distance = corner, left
  if options.linked and after and gap < LINKED_GAP then note.linked = after end
end

local function showFork(r, reach)
  local left, side = routes.fork(r, math.max(FORK_REACH, reach))
  if not left or note.corner and note.distance < left then return end
  note.corner, note.linked, note.fork, note.distance, note.side = nil, nil, true, left, side == 'R' and 1 or -1
end

local function updateRoute(dt, car)
  local p, look = car.position, car.look
  if dt > 0 then roadNetwork:step(dt, p.x, p.y, p.z, look.x, look.z) end
  -- the route chosen in TrackCue Delta when the car is on it, or else the most likely one
  local previous = route
  route = roadNetwork:pick(previous, ac.load('trackcue.route'))
  if not route or not route.on then route = roadNetwork:pick(previous) end
  -- silent when away from the line or facing the wrong way, which takes a few seconds to count as leaving the route
  if not route or not route.on or route.off > 0 or route.back > 0 then return end
  local reach = reachAt(car.speedKmh)
  showCorner(roadOf(route), route.m, reach)
  if options.forks then showFork(route, reach) end
end

local function updateTrack(car)
  local s = car.splinePosition
  if not (s >= 0 and s <= 1) then return end -- written this way it catches NaN too
  local p, look = car.position, car.look
  local step = 5 / trackLength
  if s + step > 1 then step = -step end -- at the very end the direction of the line is taken from the stretch behind
  local here, other = ac.trackProgressToWorldCoordinate(s), ac.trackProgressToWorldCoordinate(s + step)
  local facing = ((other.x - here.x) * look.x + (other.z - here.z) * look.z) * step
  -- silent when far from the line or facing the wrong way
  if (here.x - p.x) ^ 2 + (here.z - p.z) ^ 2 > MAX_OFF_LINE ^ 2 or facing < 0 then return end
  local distances = trackRoad.distances
  local n = #distances
  local i = math.min(n - 1, math.floor(s * n))
  local a, b = distances[i + 1], distances[i + 2] or (trackRoad.closed and trackRoad.length or distances[i + 1])
  showCorner(trackRoad, a + (b - a) * (s * n - i), reachAt(car.speedKmh))
end

function script.update(dt)
  note.corner, note.linked, note.fork = nil, nil, nil
  if sim.isInMainMenu or sim.isReplayActive then return end
  local car = ac.getCar(0)
  if not car then return end
  if roadNetwork then updateRoute(dt, car) elseif trackRoad then updateTrack(car) end
end

function script.windowNotes() hud.draw(note, options.alpha) end

function script.windowSettings()
  ui.setNextItemWidth(240)
  options.ahead = ui.slider('##ahead', options.ahead, 3, 10, 'Show %.0f seconds ahead')
  if ui.checkbox('Include fast bends (6)', options.fast) then options.fast = not options.fast end
  if ui.checkbox('Show the next corner too when they are linked', options.linked) then options.linked = not options.linked end
  if roadNetwork and ui.checkbox('Show which way to go at route forks', options.forks) then options.forks = not options.forks end
  ui.setNextItemWidth(240)
  options.alpha = ui.slider('##alpha', options.alpha, 0, 1, 'Background: %.2f')
  ui.offsetCursorY(8)
  if routeFile and not roadNetwork then ui.textWrapped('The route file for this map cannot be used: it is incomplete or its format is wrong.') end
  ui.textWrapped(trackRoad and string.format('%d corners found on this layout. 1 is the slowest, 6 the fastest.', #trackRoad.corners)
    or roadNetwork and 'Following the route detected on this road network. 1 is the slowest corner, 6 the fastest.'
    or 'This layout has no track line, so there are no notes here.')
end
