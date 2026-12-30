-- EXPERIMENTAL. Routes over a ROAD network (streets and junctions, nothing to do with internet access): for maps without
-- a single racing line, works out which route the car is on from its position. Draws nothing and touches no files.
-- This file is identical in TrackCue Delta and TrackCue Notes. The route file format is described in dev-docs/notes-and-routes.md.
local M = {}
local floor, sqrt, abs, max, min, huge = math.floor, math.sqrt, math.abs, math.max, math.min, math.huge

-- All distances in metres and all times in seconds
local CELL = 40 -- side of the search cells; the car looks in its own cell and the eight around it
local MAX_NODE_GAP = 35 -- with longer stretches the car could be on one that starts outside those cells
local MAX_SIDE, MAX_HEIGHT = 18, 5 -- how far from the line still counts as being on the route
local OPEN_START, OPEN_FINISH = 250, 150 -- on open routes start and finish sit slightly inside the road
local MIN_OPEN, MIN_CLOSED = OPEN_START + OPEN_FINISH + 100, 100 -- shortest usable routes
local MAX_SEAM = 50 -- most that can be missing between the last and the first node of a closed route
local MAX_LAST_SECTOR = 50 -- most the last sector may differ from the end of the route; more means the file is cut or wrong
local NO_JOIN = 200 -- an open route is not joined this close to its finish: there is nothing left to measure
local MAX_COORDINATE = 1e6
local DETECT_EVERY = 0.2
local JUMP = 100 -- moving further than this in one frame is a teleport
local LOST = 60 -- so far from the line that the route is left at once
local LEAVE_AFTER, LEAVE_WRONG_WAY_AFTER = 1.5, 8 -- time off the route or facing elsewhere until it is left
local LOOK_BACK, LOOK_AHEAD = 3, 14 -- stretches checked around the current one while following a route

---@class RouteFork
---@field [1] number Metres from the beginning of the route.
---@field [2] string Side to take to stay on the route: 'L' or 'R'.
---@field [3] string Name of the junction.

---@class Route
---@field name string
---@field closed boolean Whether it is a loop.
---@field official boolean Gets a head start over the others when several match.
---@field len number Length in metres.
---@field n integer Number of nodes.
---@field id integer[] Index in the network of each node of the route.
---@field d number[] Metres from the beginning of the route at each of its nodes.
---@field from number Metres at which the clock starts.
---@field to number Metres at which it stops.
---@field ends table[] Sectors: { name, metres at which it ends }.
---@field forks RouteFork[] In driving order.
---@field laps integer Laps already completed. Set by the app; only used to choose between routes.
---@field fav boolean? Set by the app; only used to choose between routes.
---@field on boolean? The car is on this route.
---@field m number? Metres from the beginning of the route.
---@field s number? Position from 0 to 1, where 1 is the finish. After the finish of an open route it starts again from 0.
---@field dist number Metres followed since the route was joined.
---@field fresh boolean? Joined in this frame.
---@field left boolean? Left in this frame.
---@field off number Seconds away from the line. While above 0, `m` and `s` stay where they were.
---@field back number Seconds facing away from the direction of the route.

---@class RoadNetwork
---@field X number[] World coordinates of the nodes, in metres.
---@field Y (number|false)[] Height; false when the file does not have it.
---@field Z number[]
---@field routes Route[] At least one.
---@field default string? Name of the route to show when nothing else decides.
local RoadNetwork = {}
RoadNetwork.__index = RoadNetwork

---Name of the route file for a track, without extension. Normally the id of the track itself.
---Experimental: versions of the Shutoko map come with different ids, and all of them share one file.
---@param track string Track id.
---@return string
function M.key(track) return track:find('^shuto_revival_project') and 'shuto_revival_project' or track end

-- Number within sane limits, or nil. tonumber() alone also accepts 'nan' and 'inf'
local function number(text)
  local v = tonumber(text)
  return v and v == v and abs(v) <= MAX_COORDINATE and v or nil
end

local function parseNode(net, line)
  local x, y, z = line:match('^([^;]+);([^;]*);([^;]+)$')
  if not x then return 'unknown line' end
  local height = y ~= '' and number(y)
  x, z = number(x), number(z)
  if not x or not z or height == nil then return 'wrong coordinates' end
  local i = #net.X + 1
  net.X[i], net.Y[i], net.Z[i] = x, height, z
end

local function parseRoute(net, line)
  local X, Z = net.X, net.Z
  local name, closed, official, ranges = line:match('^R;([^;]+);([01]);([01]);[%d.]+;(.+)$')
  if not name then return nil, 'wrong route' end
  local r = { name = name, closed = closed == '1', official = official == '1', id = {}, d = {}, ends = {}, forks = {}, dist = 0, off = 0, back = 0, laps = 0 }
  if ranges:gsub('%d+%-%d+', ''):find('%d') then return nil, 'wrong node ranges' end
  for a, b in ranges:gmatch('(%d+)%-(%d+)') do
    a, b = tonumber(a), tonumber(b)
    if a < 1 or b < a or b > #X then return nil, 'nodes that do not exist' end
    for i = a, b do r.id[#r.id + 1] = i end
  end
  local n, d = #r.id, 0
  if n < 2 then return nil, 'a route needs more nodes' end
  for i, node in ipairs(r.id) do
    local before = r.id[i - 1]
    if before then
      local gap = sqrt((X[node] - X[before]) ^ 2 + (Z[node] - Z[before]) ^ 2)
      if gap > MAX_NODE_GAP then return nil, 'nodes too far apart' end
      d = d + gap
    end
    r.d[i] = d
  end
  if d < (r.closed and MIN_CLOSED or MIN_OPEN) then return nil, 'route too short' end
  local first, last = r.id[1], r.id[n]
  if r.closed and (X[last] - X[first]) ^ 2 + (Z[last] - Z[first]) ^ 2 > MAX_SEAM ^ 2 then return nil, 'closed route that does not end where it begins' end
  r.len, r.n = d, n
  r.from, r.to = r.closed and 0 or OPEN_START, r.closed and d or d - OPEN_FINISH
  return r
end

local function parseSector(r, line)
  local name, d = line:match('^S;([^;]+);([%d.]+)$')
  d = number(d)
  if not r or not d then return 'wrong sector' end
  local before = r.ends[#r.ends]
  if d <= (before and before[2] or r.from) then return 'sectors out of order' end
  r.ends[#r.ends + 1] = { name, d }
end

local function parseFork(r, line)
  local d, side, name = line:match('^F;([%d.]+);([LR]);(.+)$')
  d = number(d)
  if not r or not d then return 'wrong fork' end
  if d > r.len + 1 then return 'fork past the end of the route' end
  r.forks[#r.forks + 1] = { d, side, name }
end

-- What can only be checked once the whole file has been read
local function checkRoutes(net)
  if #net.routes == 0 then return 'no routes' end
  local names = {}
  for _, r in ipairs(net.routes) do
    local ends = r.ends
    if #ends == 0 or abs(ends[#ends][2] - r.len) > MAX_LAST_SECTOR or ends[#ends - 1] and ends[#ends - 1][2] >= r.to then return 'the sectors do not end with the route' end
    if names[r.name] then return 'two routes with the same name' end
    names[r.name] = true
  end
  if net.default and not names[net.default] then return 'the default route does not exist' end
end

---Reads a route file. It is used whole or not at all: a wrong or cut file gives nil, never an error.
---@param text string? Contents of the file.
---@return RoadNetwork?
---@return string? @What is wrong with the file, when there is one.
function M.load(text)
  if type(text) ~= 'string' then return nil end
  text = text:gsub('^\239\187\191', '') -- some editors add this mark (UTF-8 BOM) when saving
  if not text:find('^SRP1%s') then return nil, 'the first line is not SRP1' end
  local net = setmetatable({ X = {}, Y = {}, Z = {}, routes = {}, default = nil, grid = {}, wait = 0 }, RoadNetwork)
  local route, problem -- route: the one being read, which owns the sectors and forks that follow
  for line in text:sub(5):gmatch('[^\r\n]+') do
    local kind = line:sub(1, 2)
    if kind == 'R;' then
      route, problem = parseRoute(net, line)
      net.routes[#net.routes + 1] = route
    elseif kind == 'S;' then problem = parseSector(route, line)
    elseif kind == 'F;' then problem = parseFork(route, line)
    elseif kind == 'D;' then net.default = line:sub(3)
    elseif line:find('%S') then problem = parseNode(net, line) end
    if problem then return nil, problem .. ': ' .. line:sub(1, 40) end
  end
  problem = checkRoutes(net)
  if problem then return nil, problem end
  -- every stretch (from node i to i + 1) goes to the cell of its first node, as a pair route, i
  for _, r in ipairs(net.routes) do
    for i = 1, r.n - 1 do
      local cell = floor(net.X[r.id[i]] / CELL) * 100003 + floor(net.Z[r.id[i]] / CELL)
      local list = net.grid[cell]
      if not list then list = {}; net.grid[cell] = list end
      list[#list + 1] = r; list[#list + 1] = i
    end
    table.sort(r.forks, function(a, b) return a[1] < b[1] end)
  end
  return net
end

---Settings for the lap timer of TrackCue Delta. Position runs from 0 to 1 and 1 is the finish; on an open route the clock starts at s0.
---@param r Route
function M.cfg(r)
  local sectors = {}
  for i, e in ipairs(r.ends) do sectors[i] = { e[1], i == #r.ends and 1 or e[2] / r.to } end
  return { s0 = r.from / r.to, off = 0, length = r.to, sectors = sectors, closed = r.closed }
end

local function position(r, d)
  if r.closed then return d / r.to % 1 end
  return d < r.to and d / r.to or (d - r.to) / r.to
end

-- Closest point of stretch i of a route: squared distance to it, metres along the route, direction and length of the stretch and its height
local function closest(net, r, i, x, z)
  local X, Z, a, b = net.X, net.Z, r.id[i], r.id[i + 1]
  local dx, dz = X[b] - X[a], Z[b] - Z[a]
  local squared = dx * dx + dz * dz
  local t = squared > 0 and max(0, min(1, ((x - X[a]) * dx + (z - Z[a]) * dz) / squared)) or 0
  local ex, ez = X[a] + dx * t - x, Z[a] + dz * t - z
  return ex * ex + ez * ez, r.d[i] + (r.d[i + 1] - r.d[i]) * t, dx, dz, sqrt(squared), net.Y[a]
end

local function leave(r) r.on, r.i, r.off, r.back, r.dist, r.left = false, nil, 0, 0, 0, true end

local function follow(net, r, dt, x, y, z, hx, hz)
  local best, stretch, d, dx, dz, length, height = huge, nil, 0, 0, 0, 1, nil
  for j = r.i - LOOK_BACK, r.i + LOOK_AHEAD do
    local i = j
    if r.closed then i = (j - 1) % (r.n - 1) + 1 end
    if i >= 1 and i < r.n then
      local e, ed, ex, ez, el, eh = closest(net, r, i, x, z)
      if e < best then best, stretch, d, dx, dz, length, height = e, i, ed, ex, ez, el, eh end
    end
  end
  if not stretch or best > LOST * LOST then return leave(r) end
  local lost = best > MAX_SIDE * MAX_SIDE or height and abs(height - y) > MAX_HEIGHT
  local facing = (dx * hx + dz * hz) / max(1e-6, length) -- cosine: 1 along the route, -1 against it
  r.off = lost and r.off + dt or 0
  r.back = facing < 0.2 and r.back + dt or 0
  if r.off > LEAVE_AFTER or r.back > LEAVE_WRONG_WAY_AFTER then return leave(r) end
  if not lost then
    local moved = d - r.m
    if r.closed then if moved < -r.len / 2 then moved = moved + r.len elseif moved > r.len / 2 then moved = moved - r.len end end
    r.i, r.m, r.s, r.dist = stretch, d, position(r, d), r.dist + moved
  end
  r.fresh = false
end

---Call every frame. Updates `on`, `m`, `s`, `dist`, `fresh`, `left`, `off` and `back` on every route.
---@param dt number Seconds since the last call, above 0.
---@param x number Position of the car.
---@param y number
---@param z number
---@param hx number Where the car faces, any length.
---@param hz number
function RoadNetwork:step(dt, x, y, z, hx, hz)
  local l = sqrt(hx * hx + hz * hz)
  if l > 1e-6 then hx, hz = hx / l, hz / l end
  local jump = self.x and (x - self.x) ^ 2 + (z - self.z) ^ 2 > JUMP * JUMP
  self.x, self.z = x, z
  local idle = false
  for _, r in ipairs(self.routes) do
    r.left = false
    if r.on then if jump then leave(r) else follow(self, r, dt, x, y, z, hx, hz) end end
    if not r.on then idle = true end
  end
  -- look for routes to join, a few times per second
  self.wait = self.wait - dt
  if not idle or self.wait > 0 and not jump then return end
  self.wait = DETECT_EVERY
  local cx, cz, found = floor(x / CELL), floor(z / CELL), {}
  for i = cx - 1, cx + 1 do for j = cz - 1, cz + 1 do
    local list = self.grid[i * 100003 + j]
    for q = 1, list and #list or 0, 2 do
      local r = list[q]
      if not r.on then
        local e, d, dx, dz, length, height = closest(self, r, list[q + 1], x, z)
        -- close enough, facing within 60 degrees of the route and not on another level of the road
        if e < MAX_SIDE * MAX_SIDE and dx * hx + dz * hz > 0.5 * length and not (height and abs(height - y) > MAX_HEIGHT) and (not found[r] or e < found[r][1]) then
          found[r] = { e, list[q + 1], d }
        end
      end
    end
  end end
  for r, f in pairs(found) do
    if r.closed or f[3] < r.to - NO_JOIN then
      r.on, r.fresh, r.left, r.i, r.m, r.s, r.dist, r.off, r.back = true, true, false, f[2], f[3], position(r, f[3]), 0, 0, 0
    end
  end
end

---How likely it is that the driver means this route, in metres followed: official ones and those already completed get a head start.
---@param r Route
---@return number
function M.score(r)
  local known = r.official or r.laps > 0
  return r.dist * (known and 1 or 0.2) + (r.official and 3000 or 0) + min(r.laps, 4) * 500 + (r.fav and 900 or 0)
end

---The route to show among those the car is on.
---@param current Route? The one shown until now: another one has to be clearly better to replace it.
---@param fixed string? Name of a route to return in any case, even when the car is not on it.
---@return Route?
function RoadNetwork:pick(current, fixed)
  if fixed then for _, r in ipairs(self.routes) do if r.name == fixed then return r end end end
  local best, bestScore = nil, -huge
  for _, r in ipairs(self.routes) do
    if r.on then
      local score = M.score(r)
      if score > bestScore then best, bestScore = r, score end
    end
  end
  if current and current.on and best and bestScore < M.score(current) + 400 then return current end
  return best
end

---Next fork of a route.
---@param r Route
---@param reach number Metres to look ahead.
---@return number? @Metres left.
---@return string? @Side to take: 'L' or 'R'.
function M.fork(r, reach)
  if not r.on then return end
  local distance, side = reach, nil
  for _, f in ipairs(r.forks) do
    local d = f[1] - r.m
    if r.closed and d < 0 then d = d + r.len end
    if d > 0 and d < distance then distance, side = d, f[2] end
  end
  if side then return distance, side end
end

return M
