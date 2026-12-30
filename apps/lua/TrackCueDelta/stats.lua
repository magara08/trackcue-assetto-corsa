-- Driving statistics written to history.csv. Never shown while driving.
-- All thresholds are in seconds, km/h, degrees at the steering wheel, g, or pedal travel from 0 to 1.
local abs, max, min = math.abs, math.max, math.min

---@class LapMetrics
---@field coasting number Seconds without pedals.
---@field stabs integer Times the throttle was fully lifted and reapplied within 1.5 s without braking or shifting.
---@field brakeTaps integer Extra brake applications within one braking zone.
---@field slides integer Opposite-lock moments.
---@field offs integer Times with four wheels off the track.
---@field downshifts integer Downshifts under braking.
---@field brakeDropSum number How much brake pressure dropped during those downshifts, added up.

---@class Stats
---@field metrics LapMetrics Of the lap in progress. A new table on every reset, so finished laps can keep theirs.
---@field steerSign number Which sign of steering × lateral g is normal in this car. Learned on the go and kept between laps.
local Stats = {}
Stats.__index = Stats

---@return Stats
function Stats.new()
  local o = setmetatable({ steerSign = 0, clock = 0 }, Stats)
  o:reset()
  return o
end

function Stats:reset()
  self.metrics = { coasting = 0, stabs = 0, brakeTaps = 0, slides = 0, offs = 0, downshifts = 0, brakeDropSum = 0 }
  self.brakeTrail = {} -- last 1.3 s of { time, brake }
  self.downshiftAt, self.braking, self.lift = nil, nil, nil
  self.coastPending, self.shiftGrace = 0, 0
end

---Average brake pressure lost during downshifts, in per cent.
---@param metrics LapMetrics
---@return number
function Stats.brakeDrop(metrics) return metrics.downshifts > 0 and metrics.brakeDropSum / metrics.downshifts * 100 or 0 end

---@param sample Sample
function Stats:step(sample)
  local dt = sample.dt
  self.clock = self.clock + dt
  local gas, brake, speed, gear, metrics, now = sample.gas, sample.brake, sample.speed, sample.gear, self.metrics, self.clock

  -- coasting; the moment around a gear change does not count
  if gear ~= self.gear then self.coastPending, self.shiftGrace, self.shiftAt = max(0, self.coastPending - 0.35), 0.3, now end
  local newGear = gear > 0 and gear ~= self.lastGear
  if newGear and gear < (self.lastGear or 0) and speed > 45 then self.downshiftAt = now end
  if gear > 0 then self.lastGear = gear end
  self.gear, self.shiftGrace = gear, max(0, self.shiftGrace - dt)
  local free = gas < 0.03 and brake < 0.03 and speed > 60
  if free and self.shiftGrace <= 0 and gear > 0 then self.coastPending = self.coastPending + dt
  elseif not free and self.coastPending > 0 then metrics.coasting, self.coastPending = metrics.coasting + self.coastPending, 0 end

  -- throttle stabs
  if gas < 0.7 and (self.gas or 0) >= 0.7 then self.lift = { time = 0 } end
  local lift = self.lift
  if lift then
    lift.time = lift.time + dt
    if gas <= 0.2 then lift.full = true end
    if brake > 0.03 or newGear or lift.time > 1.5 then self.lift = nil
    elseif gas >= 0.7 then
      if lift.full and speed > 40 then metrics.stabs = metrics.stabs + 1 end
      self.lift = nil
    end
  end
  self.gas = gas

  -- opposite lock
  local lateral, steer = sample.lateralG, sample.steer
  if abs(lateral) > 0.5 and speed > 60 then self.steerSign = self.steerSign * 0.999 + steer * lateral * dt end
  if speed > 45 and abs(lateral) > 0.35 and abs(steer) > 25 and steer * lateral * self.steerSign < 0 then
    self.slideTime, self.gripTime = (self.slideTime or 0) + dt, 0
    if self.slideTime >= 0.15 and not self.sliding then self.sliding = true; metrics.slides = metrics.slides + 1 end
  else
    self.gripTime = (self.gripTime or 0) + dt
    if self.gripTime > 0.45 then self.slideTime, self.sliding = 0, false end
  end

  if sample.wheelsOff >= 4 then
    if not self.isOff then metrics.offs = metrics.offs + 1 end
    self.isOff = true
  elseif sample.wheelsOff == 0 then self.isOff = false end

  -- brake drop on downshifts: deepest dip between two moments of braking around the shift
  local trail = self.brakeTrail
  trail[#trail + 1] = { now, brake }
  while trail[1][1] < now - 1.3 do table.remove(trail, 1) end
  if self.downshiftAt and now - self.downshiftAt > 0.5 then
    local from, highest, highestAfter, dip = self.downshiftAt - 0.7, 0, {}, 0
    for i = #trail, 1, -1 do highestAfter[i] = max(trail[i][2], highestAfter[i + 1] or 0) end
    for i = 1, #trail - 1 do
      if trail[i][1] >= from then
        highest = max(highest, trail[i][2])
        dip = max(dip, min(highest, highestAfter[i + 1]) - trail[i][2])
      end
    end
    if highest > 0.15 then metrics.downshifts, metrics.brakeDropSum = metrics.downshifts + 1, metrics.brakeDropSum + dip end
    self.downshiftAt = nil
  end

  -- one braking runs from the first touch until the throttle is back; releasing for 1 s or more starts another one
  local on, b = brake > 0.05, self.braking
  if on and b and b.released >= 1 then self:closeBraking(b); b = nil end
  if on and not b and speed > 50 then b = { time = 0, taps = 1, released = 0, gasTime = 0, blip = 0 }; self.braking = b end
  if b then
    local shiftAt = self.shiftAt or -9
    b.time = b.time + dt
    if on then
      -- a short release to downshift is not a second application
      if b.released >= 0.15 and shiftAt < now - b.released - 0.4 and not (b.blip > 0.1 and b.released < 0.6) then b.tapAt = now end
      b.released, b.blip = 0, 0
    else b.released, b.blip = b.released + dt, max(b.blip, gas) end
    if b.tapAt then -- counted a little later, in case the downshift comes after it
      if shiftAt > b.tapAt then b.tapAt = nil elseif now - b.tapAt > 0.4 then b.taps, b.tapAt = b.taps + 1, nil end
    end
    b.gasTime = gas > 0.6 and b.gasTime + dt or 0
    if b.gasTime > 0.2 and not on or b.time > 12 then self:closeBraking(b) end
  end
end

function Stats:closeBraking(b)
  self.metrics.brakeTaps = self.metrics.brakeTaps + b.taps - 1 + (b.tapAt and 1 or 0)
  self.braking = nil
end

return Stats
