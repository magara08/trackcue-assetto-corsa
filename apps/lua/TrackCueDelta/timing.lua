-- Timing core: lap clock, live delta, sectors and learned braking points.
-- Draws nothing and touches no files: feed it one sample per frame with Timer:step(sample).
local stats = require('stats')
local M = {}
local floor, abs, max, min, huge = math.floor, math.abs, math.max, math.min, math.huge

local POINT_STEP = 0.0005 -- reference laps store one point every 0.05 % of the lap
local EPSILON = 1e-9 -- rounding noise of a position; without it the last point can end up a hair past the finish
local MAX_SPEED = 130 -- m/s; nothing on wheels covers more ground than this in a frame
local MAX_FRAME_SHARE = 0.4 -- a frame never covers more of the lap than this: from 0.5 on, forwards and backwards look the same
local CLOCK_TOLERANCE = 0.5 -- s; how far the game's lap clock may be from ours and still be timing the same lap
local GAME_TIME_TOLERANCE = 0.6 -- s; same for the final lap time
local OFF_TRACK_WHEELS = 4
local FILE_HEADER = 'TCD1'

---What the timer needs to know about the timed stretch. Positions run from 0 to 1, where 1 is the finish.
---@class TimerConfig
---@field s0 number Where the clock starts; 0 on a circuit, where start and finish are the same point.
---@field length number Metres between positions 0 and 1.
---@field sectors table[] { name, position where it ends }; the last one ends at 1.
---@field closed boolean? The lap ends where it starts, so the next one begins at once.
---@field gameTimed boolean? The game times this same lap, so its time has to agree with ours for a record.

---One frame of the car. The same table is reused every frame.
---@class Sample
---@field dt number Seconds since the last frame.
---@field pos number Position from 0 to 1 as in TimerConfig.
---@field gameClock number? Lap clock of the game in seconds, when it times the same stretch.
---@field speed number km/h
---@field gas number 0 to 1
---@field brake number 0 to 1
---@field gear integer -1 reverse, 0 neutral
---@field steer number Degrees at the steering wheel.
---@field lateralG number
---@field wheelsOff integer Wheels outside of the track.
---@field ai boolean? The game or the autopilot is driving.

---A finished lap. The lists hold one value per reference point: s0, s0 + 0.0005, ...
---@class Lap
---@field time number Seconds.
---@field t number[] Seconds since the start.
---@field v number[] km/h
---@field gas number[]
---@field brake number[]
---@field gear integer[]
---@field metrics LapMetrics
---@field sectors number[]? Seconds per sector, 0 when it was not measured. Not stored in the file.
---@field complete boolean? Every reference point was measured.
---@field ai boolean?
---@field valid boolean?

---@class Timer
---@field pos number? Position in the last frame; nil after a jump, until the car is seen again.
---@field time number Seconds since the start of the lap.
---@field running boolean The clock is running.
---@field partial boolean This lap was joined halfway: it has a delta but is never saved.
---@field repeating boolean Partial on purpose: the driver went back to a saved point to repeat a section.
---@field delta number? Seconds against the reference lap at this position; negative is faster.
---@field best Lap?
---@field last Lap?
---@field pendingLap Lap? Finished, waiting for the game to confirm time and validity.
---@field summary table? { time, delta, record, valid, at } of the lap just finished.
---@field closedSector table? { index, at, time, delta, record, offTrack } of the sector just finished.
---@field clock number Seconds this timer has been fed. Only for how long to show things.
local Timer = {}
Timer.__index = Timer

---@param cfg TimerConfig
---@return Timer
function M.new(cfg)
  local o = setmetatable({
    cfg = cfg, pointCount = floor((1 - cfg.s0) / POINT_STEP + 1e-6) + 1,
    time = 0, clock = 0, running = false, partial = false, repeating = false,
    sectorResults = {}, lastSectors = {}, bestSectors = {}, brakeZones = {}, stats = stats.new(),
  }, Timer)
  o.maxBackward, o.maxForward = max(0.0015, 30 / cfg.length), max(0.01, 40 / cfg.length) -- larger moves in one frame are jumps
  o.brakeOvershoot = min(0.02, max(0.004, 60 / cfg.length)) -- how far past a braking point the cue still insists on it
  o.bounds = { cfg.s0 }
  for i, sector in ipairs(cfg.sectors) do o.bounds[i + 1] = sector[2] end
  o:resetLap()
  return o
end

function Timer:resetLap()
  self.trace = { t = {}, v = {}, gas = {}, brake = {}, gear = {} }
  self.nextPoint = 0 -- 0-based index of the next reference point to fill
  self.lapSectors, self.replacedBests = {}, {}
  self.stats:reset()
  self.sectorStart, self.sectorIndex, self.sectorOff = nil, nil, false
  self.followsGame, self.ai = false, false
end

-- Reference laps

---The lap everything is compared with.
---@return Lap?
function Timer:reference() return self.best or self.last end

---Time of a reference lap at a position.
---@param lap Lap?
---@param pos number
---@return number?
function Timer:timeAt(lap, pos)
  if not lap then return nil end
  local x = (pos - self.cfg.s0) / POINT_STEP
  if x <= 0 then return lap.t[1] end
  local i = floor(x)
  if i >= self.pointCount - 1 then
    local t, from = lap.t[self.pointCount], self.cfg.s0 + (self.pointCount - 1) * POINT_STEP
    return t + (lap.time - t) * max(0, min(1, (pos - from) / max(1e-6, 1 - from)))
  end
  return lap.t[i + 1] + (lap.t[i + 2] - lap.t[i + 1]) * (x - i)
end

---Sum of the best sectors, once there is one for each.
---@return number?
function Timer:ideal()
  local total = 0
  for k = 1, #self.cfg.sectors do
    if not self.bestSectors[k] then return nil end
    total = total + self.bestSectors[k]
  end
  return total
end

---Finds the braking points of the reference lap. Brake applications without throttle in between are one braking zone.
function Timer:buildBrakeZones()
  self.brakeZones = {}
  local lap = self:reference()
  if not lap then return end
  local zone
  for i = 1, self.pointCount do
    local pos = self.cfg.s0 + (i - 1) * POINT_STEP
    if lap.brake[i] > 0.05 then
      zone = zone or { from = pos, speed = lap.v[i], startTime = lap.t[i], peak = 0 }
      zone.to, zone.endTime, zone.peak = pos, lap.t[i], max(zone.peak, lap.brake[i])
    elseif zone and (lap.gas[i] > 0.6 or lap.t[i] - zone.endTime > 4) then
      if zone.endTime - zone.startTime > 0.2 and zone.peak > 0.3 then self.brakeZones[#self.brakeZones + 1] = zone end
      zone = nil
    end
  end
end

---Metres to the next braking point (sooner if you arrive faster than the reference lap did), and whether you are past it and still too fast.
---@param pos number?
---@param speed number km/h
---@return number?, boolean?
function Timer:nextBrake(pos, speed)
  if not pos then return nil end
  for _, zone in ipairs(self.brakeZones) do
    if pos < zone.from + self.brakeOvershoot and pos < zone.to then
      local now, reference = speed / 3.6, zone.speed / 3.6
      -- v² / 2a with 8 m/s² of braking
      local metres = (zone.from - pos) * self.cfg.length - max(0, now * now - reference * reference) / 16
      return metres, metres <= 0 and now > reference * 0.92
    end
  end
  local first = self.cfg.closed and self.brakeZones[1]
  if first then return (first.from + 1 - pos) * self.cfg.length, false end
end

-- Jumps

---The car has been moved (restart, pits, saved point): whatever was being timed is over.
---The game sends the event while the car can still show its old position, so the next frame is not used.
---@param repeating boolean? The driver asked for it, to repeat a section.
function Timer:interrupt(repeating)
  self:rejoin(repeating)
  self.skipFrame = true
end

---Forgets the lap in progress; the next frame joins the lap wherever the car is.
---@param repeating boolean?
function Timer:rejoin(repeating)
  self:resetLap()
  self.partial, self.repeating, self.pos = true, repeating or false, nil
  self.delta = self:reference() and 0 or nil
end

---Nothing to time: the car is not on this stretch any more.
function Timer:stop()
  self:resetLap()
  self.running, self.partial, self.pos, self.delta = false, false, nil, nil
end

-- Joins the lap halfway: the delta works from here on, with the clock set to that of the reference lap
function Timer:join(pos)
  self:resetLap()
  self.partial = true
  self.running = pos >= self.cfg.s0 and pos < 0.9999
  self.time = self.running and self:timeAt(self:reference(), pos) or 0
  self.delta = self.running and self:reference() and 0 or nil
end

-- Laps and sectors

function Timer:startLap()
  self:resetLap()
  self.running, self.partial, self.repeating, self.time = true, false, false, 0
  self.sectorStart, self.sectorIndex = 0, 1
  self.summary = nil
end

function Timer:closeSector(k, t)
  if self.sectorIndex == k then
    local time, best = t - self.sectorStart, self.bestSectors[k]
    local result = { index = k, at = self.clock, time = time, offTrack = self.sectorOff, delta = best and time - best }
    if not self.sectorOff and not self.ai and (not best or time < best) then
      result.record = true
      self.replacedBests[k], self.bestSectors[k] = best or false, time
    end
    self.lapSectors[k], self.lastSectors[k], self.sectorResults[k], self.closedSector = time, time, result, result
    if self.onSector then self.onSector() end
  end
  self.sectorIndex, self.sectorStart, self.sectorOff = k + 1, t, false
end

-- The whole lap stops counting as soon as the autopilot drives, sectors already closed included
function Timer:markAI()
  if self.ai then return end
  self.ai = true
  if not next(self.replacedBests) then return end
  for k, best in pairs(self.replacedBests) do self.bestSectors[k] = best or nil end
  self.replacedBests = {}
  if self.onSector then self.onSector() end
end

-- Records the stretch covered in this frame, or the part of it that belongs to one lap
function Timer:advance(from, to, t0, t1, sample)
  local trace = self.trace
  while self.nextPoint < self.pointCount do
    local pos = self.cfg.s0 + self.nextPoint * POINT_STEP
    if pos > to + EPSILON then break end
    if pos >= from - EPSILON then
      local i, share = self.nextPoint + 1, to > from and max(0, min(1, (pos - from) / (to - from))) or 1
      trace.t[i], trace.v[i], trace.gas[i], trace.brake[i] = t0 + (t1 - t0) * share, sample.speed, sample.gas, sample.brake
      trace.gear[i] = max(0, sample.gear)
    end
    self.nextPoint = self.nextPoint + 1
  end
  for k = 2, #self.bounds - 1 do
    local bound = self.bounds[k]
    if from < bound and to >= bound then
      local t = t0 + (t1 - t0) * (bound - from) / (to - from)
      if self.sectorIndex == k - 1 then self:closeSector(k - 1, t)
      -- joined halfway: this is the first sector seen from its beginning. Otherwise the car only rolled back a little
      elseif not self.sectorIndex then self.sectorIndex, self.sectorStart, self.sectorOff = k, t, false end
    end
  end
end

function Timer:finishLap(t)
  self:closeSector(#self.cfg.sectors, t)
  local lap = self.trace
  lap.time, lap.metrics, lap.ai, lap.sectors, lap.complete = t, self.stats.metrics, self.ai, self.lapSectors, not self.partial
  for i = 1, self.pointCount do if not lap.t[i] then lap.complete = false break end end
  for k = 1, #self.cfg.sectors do lap.sectors[k] = lap.sectors[k] or 0 end
  self.running, self.pendingLap, self.pendingAt = false, lap, self.clock
end

---Takes over the lap just driven on another timer when the timed stretch has only now been learned.
---@param old Timer Started at the same point of the track, so its reference points are the same ones.
---@param dt number Length of the last frame: the finish can be up to that far from the last point recorded.
---@return boolean @Whether there was a whole lap to take.
function Timer:adopt(old, dt)
  if not old.running or old.partial then return false end
  local lap = { time = old.time, t = {}, v = {}, gas = {}, brake = {}, gear = {}, metrics = old.stats.metrics, ai = old.ai, complete = true, sectors = {} }
  local source, reach = old.trace, self:frameReach(dt) + 2 * POINT_STEP
  for i = 1, self.pointCount do
    if source.t[i] then
      lap.t[i], lap.v[i], lap.gas[i], lap.brake[i], lap.gear[i] = source.t[i], source.v[i], source.gas[i], source.brake[i], source.gear[i]
    else
      local from = i - 1
      if from < 1 or (self.pointCount - from) * POINT_STEP > reach then return false end
      -- the last few metres, at the speed of the last point
      lap.t[i] = lap.t[from] + POINT_STEP * self.cfg.length / max(5, lap.v[from] / 3.6)
      lap.v[i], lap.gas[i], lap.brake[i], lap.gear[i] = lap.v[from], lap.gas[from], lap.brake[from], lap.gear[from]
    end
  end
  lap.time = max(lap.time, lap.t[self.pointCount])
  for k = 1, #self.cfg.sectors do
    local time = self:timeAt(lap, self.bounds[k + 1]) - (k == 1 and 0 or self:timeAt(lap, self.bounds[k]))
    lap.sectors[k], self.lastSectors[k] = time, time
    if not lap.ai then self.bestSectors[k] = time end
    self.sectorResults[k] = { index = k, at = self.clock, time = time, record = not lap.ai }
  end
  self.pendingLap, self.pendingAt = lap, self.clock
  return true
end

---Closes the finished lap once the game has had time to say what it thinks of it.
---@param gameTime number? Lap time of the game in seconds, if it reported one for this lap.
---@param valid boolean
---@return Lap? @nil when there was nothing worth saving.
---@return boolean? @Whether it is the new best lap.
function Timer:finalize(gameTime, valid)
  local lap = self.pendingLap
  self.pendingLap = nil
  if not lap or not lap.complete then return nil end
  local agrees = gameTime and abs(gameTime - lap.time) < GAME_TIME_TOLERANCE
  if agrees then lap.time = gameTime end
  local disagrees = gameTime and not agrees and self.cfg.gameTimed
  lap.valid = valid and not lap.ai and not disagrees
  local reference, best = self:reference(), self.best
  local summary = { time = lap.time, valid = lap.valid, at = self.clock, delta = reference and lap.time - reference.time }
  self.last = lap
  if lap.valid and (agrees or not self.cfg.gameTimed) and (not best or lap.time < best.time) then
    self.best, summary.record = lap, true
  end
  if summary.record or not self.best then self:buildBrakeZones() end
  self.summary = summary
  return lap, summary.record
end

-- Every frame

-- Most of the lap that a frame can cover. Long frames cover more, and a stutter is not a teleport
function Timer:frameReach(dt) return max(self.maxForward, min(MAX_FRAME_SHARE, MAX_SPEED * dt / self.cfg.length)) end

-- Our clock follows the one of the game once both have been seen to agree
function Timer:nextTime(sample)
  local time, game = self.time + sample.dt, sample.gameClock
  if not self.running or self.partial or not game then return time end
  if self.followsGame then
    -- on the finish the game's clock has already gone back to 0 for the next lap
    if game > self.time - CLOCK_TOLERANCE then time = max(self.time, game) end
  elseif self.time > 1 and abs(game - time) < CLOCK_TOLERANCE then self.followsGame = true end
  return time
end

---@param sample Sample
function Timer:step(sample)
  self.clock = self.clock + sample.dt
  if self.skipFrame then self.skipFrame = false return end
  local from, to, start = self.pos, sample.pos, self.cfg.s0
  self.pos = to
  if not from then return self:join(to) end

  local moved = to - from
  local wrapped = moved < -0.5 -- past the finish
  local reach = self:frameReach(sample.dt)
  if wrapped then
    if from < 1 - reach or to > reach then return self:join(to) end
    moved = moved + 1
  elseif moved < -self.maxBackward or moved > reach then return self:join(to) end

  if self.running then
    if sample.ai then self:markAI() end
    local t0, t1 = self.time, self:nextTime(sample)
    self.time = t1
    if wrapped then t1 = t0 + (t1 - t0) * (1 - from) / max(EPSILON, moved) end
    self:advance(from, wrapped and 1 or to, t0, t1, sample)
    if sample.wheelsOff >= OFF_TRACK_WHEELS then self.sectorOff = true end
    self.stats:step(sample)
    if wrapped then self:finishLap(t1) end
  end

  if not self.running and to >= start and (wrapped or from < start) then
    local elapsed = sample.dt * (to - start) / max(EPSILON, moved) -- since the start line was crossed, within this frame
    self:startLap()
    self.time, self.ai = elapsed, sample.ai or false
    self:advance(start, to, 0, elapsed, sample)
  end
  if self.running then
    local reference = self:timeAt(self:reference(), to)
    self.delta = reference and self.time - reference
  end
end

-- Plain text files

---@param lap Lap
---@return string
function M.lapToText(lap)
  local m = lap.metrics
  local lines = { string.format('%s;%.3f;%d;%.2f;%d;%d;%d;%d;%.0f', FILE_HEADER, lap.time, #lap.t, m.coasting, m.stabs, m.brakeTaps, m.slides, m.offs, stats.brakeDrop(m)) }
  for i = 1, #lap.t do lines[i + 1] = string.format('%.3f;%.1f;%.2f;%.2f;%d', lap.t[i], lap.v[i], lap.gas[i], lap.brake[i], lap.gear[i]) end
  return table.concat(lines, '\n')
end

-- Number that is 0 or more, or nil. tonumber() alone also takes 'nan', 'inf' and hexadecimal
local function number(text)
  local v = text and text:find('^[%d.]+$') and tonumber(text)
  return v and v < huge and v or nil
end

---Reads a saved lap. A file that is damaged in any way is not used at all.
---@param text string?
---@param pointCount integer Reference points of this layout; a lap over another stretch has a different number.
---@return Lap?
function M.lapFromText(text, pointCount)
  local nextLine = (text or ''):gmatch('[^\r\n]+')
  local head, fields = nextLine(), {}
  if not head then return nil end
  for field in head:gmatch('[^;]+') do fields[#fields + 1] = field end
  if fields[1] ~= FILE_HEADER or #fields ~= 9 then return nil end
  for i = 2, 9 do
    fields[i] = number(fields[i])
    if not fields[i] then return nil end
  end
  if fields[3] ~= pointCount or fields[2] <= 0 then return nil end
  local drop = fields[9]
  local lap = { time = fields[2], t = {}, v = {}, gas = {}, brake = {}, gear = {}, metrics = {
    coasting = fields[4], stabs = fields[5], brakeTaps = fields[6], slides = fields[7], offs = fields[8],
    downshifts = drop > 0 and 1 or 0, brakeDropSum = drop / 100 } }
  local count = 0
  for line in nextLine do
    local t, v, gas, brake, gear = line:match('^([%d.]+);([%d.]+);([%d.]+);([%d.]+);(%d+)$')
    t, v, gas, brake, gear = number(t), number(v), number(gas), number(brake), number(gear)
    if not (t and v and gas and brake and gear) or count > 0 and t < lap.t[count] then return nil end
    count = count + 1
    lap.t[count], lap.v[count], lap.gas[count], lap.brake[count], lap.gear[count] = t, v, gas, brake, gear
  end
  return count == pointCount and lap or nil
end

---@param timer Timer
---@return string
function M.sectorsToText(timer)
  local lines = { 'sector;best;last' }
  for k, sector in ipairs(timer.cfg.sectors) do
    lines[k + 1] = string.format('%s;%.3f;%.3f', sector[1], timer.bestSectors[k] or 0, timer.lastSectors[k] or 0)
  end
  return table.concat(lines, '\n')
end

---Reads saved sector times into a timer, keeping the ones it already has when they are better.
---@param timer Timer
---@param text string?
function M.readSectors(timer, text)
  local nextLine = (text or ''):gmatch('[^\r\n]+')
  nextLine() -- column names
  for k, sector in ipairs(timer.cfg.sectors) do
    local name, best, last = (nextLine() or ''):match('^([^;]+);([^;]+);([^;]+)$')
    if name ~= sector[1] then return end -- another set of sectors, or a damaged file: the rest cannot be trusted either
    best, last = number(best), number(last)
    if best and best > 0 then timer.bestSectors[k] = min(best, timer.bestSectors[k] or huge) end
    if last and last > 0 then timer.lastSectors[k] = timer.lastSectors[k] or last end
  end
end

return M
