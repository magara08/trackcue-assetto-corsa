-- The timed stretch of a track: where the clock starts and stops, and the sectors in between.
-- Positions of the track itself run from 0 to 1 along its line. Timer positions are counted from the finish line instead:
-- 0 = finish, s0 = where the clock starts (0 on a circuit), 1 = finish again.
local M = {}

local SECTOR_LENGTH, MIN_SECTORS, MAX_SECTORS = 500, 3, 14 -- metres, and as many as fit in the sector table
local MAX_NAME = 17 -- bytes that fit in the sector table
local SAME_POINT = 25 -- metres; closer than this, two points are the same one
local MIN_LENGTH = 100 -- metres
local MIN_SPEED = 15 -- km/h; slower than this the car may just have been placed there
local JUST_STARTED = 1 -- seconds on a lap clock that has started in this frame

-- Hand-made sectors, by track and layout (lower case)
local KNOWN_LAYOUTS = {
  -- Tourist lap of the Nordschleife, bridge to gantry: a community layout, not part of the game. It starts after the
  -- finish line, so the clock does not run between 0 and s0
  ['ks_nordschleife/ae nordtouristbtgb'] = { s0 = 0.0837, sectors = {
    { 'T13', 0.150 }, { 'Hatzenbach', 0.212 }, { 'Flugplatz', 0.262 }, { 'Aremberg', 0.326 }, { 'Adenauer Forst', 0.396 },
    { 'Kallenhard', 0.450 }, { 'Wehrseifen', 0.503 }, { 'Bergwerk', 0.579 }, { 'Klostertal', 0.701 }, { 'Karussell', 0.747 },
    { 'Brünnchen', 0.846 }, { 'Pflanzgarten', 0.916 }, { 'Schwalbenschwanz', 0.956 }, { 'Galgenkopf', 1 } } },
}

---Share of the track within which two points are the same one.
local function tolerance(length) return math.max(0.002, SAME_POINT / math.max(MIN_LENGTH, length)) end

---Positions are saved with 5 decimals, so they are used with 5 decimals from the start: otherwise the next session could
---expect another number of reference points and reject the best lap.
---@param pos number
---@return number
function M.round(pos) return tonumber(string.format('%.5f', pos)) % 1 end

-- Name the track gives to a position, if it is worth showing
local function sectorName(pos)
  local ok, name = pcall(ac.getTrackSectorName, pos % 1)
  if not ok or type(name) ~= 'string' then return nil end
  name = name:gsub('^%s+', ''):gsub('%s+$', ''):gsub('[;\r\n]', ' ')
  return #name > 0 and not name:upper():match('^KM%s*%d') and name or nil
end

-- Cuts a name to the space there is, without splitting a UTF-8 character
local function shorten(name)
  if #name <= MAX_NAME then return name end
  local last = MAX_NAME
  while last > 0 and name:byte(last + 1) >= 128 and name:byte(last + 1) < 192 do last = last - 1 end
  return (name:sub(1, last):gsub('%s+$', ''))
end

---@class TrackConfig : TimerConfig
---@field off number Track position of the finish line. Timer position = (track position - off) % 1.
---@field handMade boolean? The timed stretch is known and does not have to be learned.

---Timer settings for a layout: hand-made ones if there are, otherwise sectors of about 500 m named by the track when it can.
---@param track string
---@param layout string
---@param length number Metres.
---@param start number? Track positions of the start and finish lines, once learned.
---@param finish number?
---@return TrackConfig
function M.get(track, layout, length, start, finish)
  length = math.max(MIN_LENGTH, length or 0)
  local known = KNOWN_LAYOUTS[(track .. '/' .. layout):lower()]
  if known then return { s0 = known.s0, off = 0, length = length, handMade = true, sectors = known.sectors } end
  start, finish = start or 0, finish or start or 0
  local s0 = (start - finish) % 1
  if s0 < tolerance(length) or s0 > 1 - tolerance(length) then s0 = 0 end
  local count = math.max(MIN_SECTORS, math.min(MAX_SECTORS, math.floor((1 - s0) * length / SECTOR_LENGTH + 0.5)))
  local sectors, used = {}, {}
  for i = 1, count do
    -- the name found most often along the sector
    local from, to, found, best = s0 + (1 - s0) * (i - 1) / count, s0 + (1 - s0) * i / count, {}, nil
    for j = 0, 39 do
      local name = sectorName(from + (to - from) * (j + 0.5) / 40 + finish)
      if name then
        found[name] = (found[name] or 0) + 1
        if not best or found[name] > found[best] then best = name end
      end
    end
    local name = shorten(best or 'Sector ' .. i)
    used[name] = (used[name] or 0) + 1
    if used[name] > 1 then name = name .. ' ' .. used[name] end
    sectors[i] = { name, i == count and 1 or to }
  end
  return { s0 = s0, off = finish, length = length, sectors = sectors, closed = s0 == 0, gameTimed = s0 == 0 }
end

---@class LayoutLearner
---@field start number Track position where the game starts its clock.
---@field finish number Track position where it stops it.
---@field sure boolean A whole lap has confirmed both.
---@field confirmed boolean? Set when that happens; whoever saves the layout clears it.
local Learner = {}
Learner.__index = Learner

---Learns where the game starts and stops its lap clock, by watching the clock and the lap count.
---@param length number Metres.
---@param start number? As learned in an earlier session.
---@param finish number?
---@param sure boolean?
---@return LayoutLearner
function M.learner(length, start, finish, sure)
  return setmetatable({ length = length, start = start or 0, finish = finish or start or 0, sure = sure or false,
    tolerance = tolerance(length), candidates = {} }, Learner)
end

function Learner:isFar(a, b)
  local d = math.abs(a - b) % 1
  return math.min(d, 1 - d) > self.tolerance
end

-- Takes a new start or finish if it really is another point. A confirmed one only changes when the new point shows up twice in a row
function Learner:accept(key, pos)
  if not self:isFar(pos, self[key]) then self.candidates[key] = nil return false end
  local candidate = self.candidates[key]
  if self.sure and not (candidate and not self:isFar(pos, candidate)) then self.candidates[key] = pos return false end
  self[key], self.candidates[key] = M.round(pos), nil
  return true
end

---The car has been moved or the session restarted: the clock going back to 0 says nothing about the start line.
---The next frame can still show the old values, so it is not used either.
function Learner:interrupt() self.clock, self.skipFrame = nil, true end

---@param pos number Track position.
---@param speed number km/h
---@param clock number Lap clock of the game in seconds.
---@param laps integer Laps completed according to the game.
---@return boolean? changed The start or the finish are now somewhere else.
---@return boolean? started The clock has started in this frame.
function Learner:step(pos, speed, clock, laps)
  if self.skipFrame then self.skipFrame = false return end
  local lastPos, lastClock, lastLaps = self.pos, self.clock, self.laps
  self.pos, self.clock, self.laps = pos, clock, laps
  if not lastClock or speed < MIN_SPEED then return end
  if laps == lastLaps + 1 and clock == 0 and lastClock > 0 then -- the clock stops here or starts again: the next frame tells
    self.laps = lastLaps
    return
  end
  local fresh = clock > 0 and clock < JUST_STARTED
  local origin = (pos - speed / 3.6 * clock / self.length) % 1 -- where the car was when the clock started
  local changed, started, lapDone = false, false, laps == lastLaps + 1
  if lapDone then changed = self:accept('finish', fresh and origin or lastPos) end
  if fresh and (lastClock == 0 or clock < lastClock) then
    started = true
    if self:accept('start', origin) then
      changed = true
      if not self.sure then self.finish = self.start end -- until the finish is seen, assume a circuit
    end
  end
  -- only now: on a circuit whose line is not at 0, start and finish are found in this same frame
  if lapDone and not self.sure then self.sure, self.confirmed = true, true end
  return changed, started
end

return M
