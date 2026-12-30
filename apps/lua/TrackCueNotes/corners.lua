-- Finds the corners of a road from its line alone. Draws nothing and touches no files.
-- The algorithm and its limits are explained in dev-docs/notes-and-routes.md.
local M = {}
local floor, sqrt, abs, max, min, pi = math.floor, math.sqrt, math.abs, math.max, math.min, math.pi

local SPACING = 3 -- metres between points once the line is evenly spaced
local MIN_POINTS = 20 -- a shorter road has no corners worth finding
local MIN_CURVATURE = 1 / 300 -- 1/m: anything wider than 300 m is a straight
local MIN_ANGLE = 15 -- degrees a bend has to turn to be worth a note
local MAX_BREAK = 18 -- metres of straight that still belong to the same corner
-- Severity by the radius of the tightest point, in metres: below the first one is 1 (the slowest corners), from the last one on is 6 (the fastest)
local SEVERITY_RADII = { 25, 40, 65, 100, 160 }

---@class Corner
---@field entry number Metres from the beginning of the line to where it begins. On a closed road the other two may run past the length: the corner lies across the finish.
---@field tightest number Metres to its tightest point.
---@field exit number Metres to its end.
---@field side integer 1 right, -1 left.
---@field angle number Degrees turned.
---@field radius number Metres, at the tightest point.
---@field severity integer 1 (slowest) to 6 (fastest).

---@param radius number Metres.
---@return integer @1 (slowest) to 6 (fastest).
function M.severity(radius)
  for i, limit in ipairs(SEVERITY_RADII) do if radius < limit then return i end end
  return 6
end

-- Points every `step` metres along the line, from index 0
local function resample(X, Z, distances, length, count, step)
  local n, px, pz, j = #X, {}, {}, 1
  for i = 0, count - 1 do
    local d = i * step
    while j < n and distances[j + 1] < d do j = j + 1 end
    local a, b = j, j < n and j + 1 or 1
    local gap = (j < n and distances[j + 1] or length) - distances[j]
    local t = gap > 0 and (d - distances[j]) / gap or 0
    px[i], pz[i] = X[a] + (X[b] - X[a]) * t, Z[a] + (Z[b] - Z[a]) * t
  end
  return px, pz
end

-- Index where to start looking for corners. On a closed road it has to be a straight, long enough not to be a break
-- within a corner, or the corner the search starts in would be cut in two
local function searchStart(curvature, count, step)
  local anyStraight, run = nil, 0
  for q = 0, 2 * count - 1 do
    local i = q % count
    if abs(curvature[i]) <= MIN_CURVATURE then
      anyStraight, run = anyStraight or i, run + 1
      if run * step > MAX_BREAK then return i end
    else run = 0 end
  end
  return anyStraight or 0
end

---Finds the corners of a road.
---@param X number[] World coordinates of points along the road, in metres and in driving order.
---@param Z number[]
---@param closed boolean Whether the last point leads back to the first.
---@return Corner[] @In driving order.
---@return number[] @Metres from the beginning of the line to each of the points.
---@return number @Length of the line in metres.
function M.build(X, Z, closed)
  local distances, n = { 0 }, #X
  for i = 2, n do distances[i] = distances[i - 1] + sqrt((X[i] - X[i - 1]) ^ 2 + (Z[i] - Z[i - 1]) ^ 2) end
  if n < 3 then return {}, distances, distances[n] or 0 end
  local length = distances[n] + (closed and sqrt((X[1] - X[n]) ^ 2 + (Z[1] - Z[n]) ^ 2) or 0)
  local count = floor(length / SPACING)
  if not (count >= MIN_POINTS and count < math.huge) then return {}, distances, length end -- written this way it catches NaN too
  local step = closed and length / count or SPACING
  local px, pz = resample(X, Z, distances, length, count, step)
  local function wrap(i) if closed then return i % count end return max(0, min(count - 1, i)) end

  -- curvature: change of heading over 12 m, positive to the right, and then smoothed with its neighbours
  local raw, curvature = {}, {}
  for i = 0, count - 1 do
    local a, b, c = wrap(i - 2), i, wrap(i + 2)
    local ux, uz, vx, vz = px[b] - px[a], pz[b] - pz[a], px[c] - px[b], pz[c] - pz[b]
    local lu, lv = sqrt(ux * ux + uz * uz), sqrt(vx * vx + vz * vz)
    raw[i] = lu > 0.1 and lv > 0.1 and math.atan2(ux * vz - uz * vx, ux * vx + uz * vz) / ((lu + lv) / 2) or 0
  end
  for i = 0, count - 1 do curvature[i] = (raw[wrap(i - 1)] + 2 * raw[i] + raw[wrap(i + 1)]) / 4 end

  -- bends: stretches that keep turning to the same side, with short breaks at most
  local first = closed and searchStart(curvature, count, step) or 0
  local bends, bend = {}, nil
  for q = first, first + count - 1 do
    local k = curvature[wrap(q)]
    local side = k > MIN_CURVATURE and 1 or k < -MIN_CURVATURE and -1 or 0
    if bend and (side == -bend.side or side == 0 and (q - bend.last) * step > MAX_BREAK) then bends[#bends + 1] = bend; bend = nil end
    if side ~= 0 then
      if not bend then bend = { side = side, first = q, turned = 0, top = 0 } end
      bend.last = q
      if abs(k) > bend.top then bend.top, bend.peak = abs(k), q end
    end
    if bend then bend.turned = bend.turned + k * step end
  end
  bends[#bends + 1] = bend

  local list = {}
  for _, b in ipairs(bends) do
    local angle = abs(b.turned) * 180 / pi
    if angle >= MIN_ANGLE then
      -- the search may have started anywhere on a closed road, so corners past the end belong to the beginning
      local shift = b.first >= count and length or 0
      local radius = 1 / b.top
      list[#list + 1] = {
        entry = b.first * step - shift, tightest = b.peak * step - shift, exit = b.last * step - shift,
        side = b.side, angle = angle, radius = radius, severity = M.severity(radius),
      }
    end
  end
  table.sort(list, function(a, b) return a.entry < b.entry end)
  return list, distances, length
end

---Next corner from a point of the road. A corner is the next one until its tightest point is behind.
---@param list Corner[] As returned by build().
---@param distance number Metres from the beginning of the line.
---@param length number
---@param closed boolean
---@return Corner?
---@return number? @Metres to its entry; negative once inside.
---@return Corner? @The corner after it. On an open road, nil after the last one.
---@return number? @Metres from the exit of the first to the entry of the second.
function M.next(list, distance, length, closed)
  local n = #list
  -- on a closed road a corner may begin before the finish line and end after it, or be the first of the next lap
  for lap = closed and -1 or 0, closed and 1 or 0 do
    for i = 1, n do
      local corner = list[i]
      if corner.tightest + lap * length > distance then
        local after, over = list[i + 1], 0
        if not after and closed and n > 1 then after, over = list[1], length end
        return corner, corner.entry + lap * length - distance, after, after and after.entry + over - corner.exit
      end
    end
  end
end

return M
