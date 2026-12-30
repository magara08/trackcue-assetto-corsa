-- TrackCue Delta: a minimal time attack HUD. Everything stays on this PC, no network access.
-- This file connects the game with the rest: timing.lua measures laps, track.lua knows the timed stretch, routes.lua finds
-- routes on road networks (experimental), storage.lua keeps the files and hud.lua draws.
local timing, track, routes = require('timing'), require('track'), require('routes')
local storage, hud, stats = require('storage'), require('hud'), require('stats')

local CONFIRM_AFTER = 0.5 -- s after the finish: by then the game has its lap time and validity ready
local CONFIRM_LIMIT = 3 -- s; its finish line can be a few metres from ours, which takes a while at low speed
local RETURN_WINDOW = 1 -- s after returning to a saved point in which a jump of the car is that one
local SHOW_FINISHED_ROUTE = 8 -- s before the screen moves on to another route

local sim = ac.getSim()
local carID, trackID, layoutID, trackLength = ac.getCarID(0) or 'car', ac.getTrackID(), ac.getTrackLayout(), sim.trackLengthM
local DATA = ac.getFolder(ac.FolderID.ACDocuments) .. '/TrackCueDelta/'
local TRACK_DIR = DATA .. carID .. '__' .. ac.getTrackFullID('__')

local options = ac.storage({ live = true, records = true, flash = true, table = false, alpha = 0.7, route = '' })

-- Optional route file for road networks such as Shutoko. Other tracks use their own racing line
local networkKey = routes.key(trackID)
local routeFile = DATA .. 'routes/' .. networkKey .. '.csv'
local network = routes.load(io.load(routeFile))

---Laps of one car on one timed stretch.
---@class Session
---@field cfg TimerConfig
---@field timer Timer
---@field store Store
---@field route Route? Only on road networks.

---Everything that hud.lua needs.
---@class AppState
---@field session Session The one on screen.
---@field sample Sample Last frame of the car.
---@field stillFor number Seconds standing still or in the pit lane.
---@field message string? Short answer to a button, and when it was given.
local app = {
  options = options, network = network, hasLine = network ~= nil or ac.hasTrackSpline() and trackLength > 100,
  session = nil, sample = {}, stillFor = 0, message = nil, messageAt = -99,
  routeFileProblem = not network and io.fileExists(routeFile),
}
local sample = app.sample
local learner ---@type LayoutLearner?
local layoutStore ---@type Store? Only while layout.csv exists but cannot be read.
local layoutRetryAt = 0

local function say(text) app.message, app.messageAt = text, os.preciseClock() end

-- Sessions

local function readBest(timer, store)
  local text = store:read('best')
  local lap = timing.lapFromText(text, timer.pointCount)
  store.damaged.best = text and not lap or nil
  return lap
end

---@param dir string
---@param cfg TimerConfig
---@param previous Store? Store of the layout this one replaces.
---@return Session
local function openSession(dir, cfg, previous)
  local timer, store = timing.new(cfg), storage.open(dir, previous)
  timer.best = readBest(timer, store)
  timer.last = timing.lapFromText(store:read('last'), timer.pointCount)
  timing.readSectors(timer, store:read('sectors'))
  timer:buildBrakeZones()
  timer.onSector = function()
    if learner and not learner.sure then return end -- the timed stretch may still change
    store:write('sectors', timing.sectorsToText(timer))
  end
  return { cfg = cfg, timer = timer, store = store }
end

local function show(session)
  app.session = session
  if session.route then ac.store('trackcue.route', session.route.name) end -- TrackCue Notes follows the same route
end

-- Every route has its own session, opened when it is needed for the first time
local function routeSession(route)
  if not route.session then
    route.session = openSession(route.dir, routes.cfg(route))
    route.session.route = route
  end
  return route.session
end

-- Starts timing the stretch between two points of the track
local function openLayout(start, finish)
  local old = app.session
  local session = openSession(TRACK_DIR, track.get(trackID, layoutID, trackLength, start, finish), old and old.store)
  if old then session.timer.clock, session.timer.stats.steerSign = old.timer.clock, old.timer.stats.steerSign end
  show(session)
end

-- Files that could not be read earlier may be available now. Their laps have to be known before deciding on a new best one
local function readMissing(session)
  local timer, store = session.timer, session.store
  if store.unreadable.best then
    local lap = readBest(timer, store)
    if lap and (not timer.best or lap.time < timer.best.time) then
      timer.best, store.unsaved.best = lap, nil
      timer:buildBrakeZones()
    end
  end
  if store.unreadable.sectors then
    timing.readSectors(timer, store:read('sectors'))
    if not store.unreadable.sectors then store.unsaved.sectors = timing.sectorsToText(timer) end
  end
  for name in pairs(store.unreadable) do store:read(name) end
end

local function saveLap(session, lap, record)
  local store, m = session.store, lap.metrics
  local head = { 'date;time;valid;coasting_s;throttle_stabs;extra_brake_taps;slides;offs' }
  local row = { os.date('%Y-%m-%d %H:%M'), string.format('%.3f', lap.time), lap.valid and 1 or 0, string.format('%.1f', m.coasting), m.stabs, m.brakeTaps, m.slides, m.offs }
  for k, sector in ipairs(session.cfg.sectors) do
    head[k + 1], row[#row + 1] = sector[1], string.format('%.3f', lap.sectors[k])
  end
  head[#head + 1] = 'brake_drop_on_downshift_pct'
  row[#row + 1] = string.format('%.0f', stats.brakeDrop(m))
  local text = timing.lapToText(lap)
  store:write('last', text)
  if record then store:write('best', text) end
  store:addLap(table.concat(head, ';'), table.concat(row, ';'))
  if session.route then session.route.laps = session.route.laps + 1 end
end

-- Finished laps

-- What the game said about the last lap, as of the last frame driven. Kept here because on a restart the game forgets the cuts
-- before telling anybody about it
local gameLap = { count = nil, seenAt = -99, time = 0, valid = false }

-- A lap counts when the game says it is valid or it counted no cuts in it. ac.onLapCompleted has a flag for this too, but it was
-- seen to be true for a lap with a cut, so it is not used
local function watchGameLaps(car, clock)
  if gameLap.count and car.lapCount > gameLap.count then gameLap.seenAt = clock end
  gameLap.count, gameLap.time = car.lapCount, car.previousLapTimeMs / 1000
  gameLap.valid = car.isLastLapValid or car.lastLapCutsCount == 0
end

---Saves the finished lap of a session, if there is one waiting.
---@param session Session
---@param now boolean? Do not wait for the game: the session is about to end.
local function closeLap(session, now)
  local timer = session.timer
  if not timer.pendingLap then return end
  local waited, time, valid = timer.clock - timer.pendingAt, nil, true
  if not session.route then -- on road networks the game times nothing
    local confirmed = math.abs(gameLap.seenAt - timer.pendingAt) < CONFIRM_LIMIT
    if not now and not confirmed and waited <= CONFIRM_LIMIT then return end
    time, valid = confirmed and gameLap.time or nil, gameLap.valid
  end
  if not now and waited <= CONFIRM_AFTER then return end
  if next(session.store.unreadable) then readMissing(session) end
  local lap, record = timer:finalize(time, valid)
  if lap then saveLap(session, lap, record) end
end

local function eachSession(action)
  if not network then return action(app.session) end
  for _, route in ipairs(network.routes) do if route.session then action(route.session) end end
end
local function closeLapNow(session) closeLap(session, true) end

-- Repeat a section: store the state of the car and go back to it

local savedPoint, returnedAt = nil, -99
local saveButton = ac.ControlButton('trackcuedelta/Save point', { keyboard = { key = ui.KeyIndex.Insert } })
-- not Home: that key also opens the console of the game
local returnButton = ac.ControlButton('trackcuedelta/Return to point', { keyboard = { key = ui.KeyIndex.End } })
app.saveButton, app.returnButton = saveButton, returnButton

---The car is about to appear somewhere else.
---@param repeating boolean?
local function carMoved(repeating)
  eachSession(closeLapNow)
  eachSession(function(session) session.timer:interrupt(repeating) end)
  if learner then learner:interrupt() end
end
local function isReturning() return os.preciseClock() - returnedAt < RETURN_WINDOW end

saveButton:onPressed(function()
  ac.saveCarStateAsync(function(err, data)
    if err and #tostring(err) > 0 or not data then say('Point not saved') else savedPoint = data; say('Point saved') end
  end)
end)
returnButton:onPressed(function()
  if not savedPoint then say('No point saved')
  elseif ac.loadCarState(savedPoint) then returnedAt = os.preciseClock(); carMoved(true)
  else say('Practice only') end
end)
-- fires for every teleport. For a saved point it does twice: in that frame and in the next one
ac.onCarJumped(0, function() carMoved(isReturning()) end)
ac.onSessionStart(function() returnedAt = -99; carMoved(false) end)
ac.onRelease(function()
  eachSession(closeLapNow)
  storage.flushAll()
end)

-- Start

-- Where the clock starts and stops on this layout, if already learned. While the file cannot be read nothing is timed: guessing
-- would set the saved laps aside
local function openTrack()
  local store = layoutStore or storage.open(TRACK_DIR)
  local start, finish, sure = (store:read('layout') or ''):match('^([%d.]+);([%d.]+);([01])%s*$')
  start, finish = tonumber(start), tonumber(finish)
  if not start or not finish or start >= 1 or finish >= 1 then start, finish, sure = nil, nil, nil end
  if app.session then app.session.store.unreadable, app.session = {}, nil end
  openLayout(start, finish)
  if app.session.cfg.handMade then store.unreadable.layout = nil
  else learner = track.learner(trackLength, start, finish, sure == '1') end
  layoutStore, layoutRetryAt = store.unreadable.layout and store or nil, os.preciseClock() + 1
end

if network then
  -- on screen starts the route with most laps
  local taken, first = {}, nil
  for _, route in ipairs(network.routes) do
    route.dir = DATA .. carID .. '__' .. networkKey .. '__' .. storage.routeFolder(route.name, taken)
    local history = io.load(route.dir .. '/history.csv')
    route.laps = history and select(2, history:gsub('\n%d', '')) or 0
    if not first or route.laps > first.laps or route.laps == first.laps and route.name == network.default then first = route end
  end
  first.fav = true
  show(routeSession(first))
else
  openTrack()
end

-- Every frame

local function readCar(dt, car)
  sample.dt, sample.speed, sample.gas, sample.brake, sample.gear = dt, car.speedKmh, car.gas, car.brake, car.gear
  sample.steer, sample.lateralG, sample.wheelsOff, sample.ai = car.steer, car.acceleration.x, car.wheelsOutside, car.isAIControlled
end

local function updateNetwork(dt, car)
  local position, look, now = car.position, car.look, os.preciseClock()
  network:step(dt, position.x, position.y, position.z, look.x, look.z)
  sample.wheelsOff = 0 -- the game does not know where these roads end
  for _, route in ipairs(network.routes) do
    if route.on then
      local session = routeSession(route)
      if route.fresh then session.timer:rejoin(isReturning()) end
      sample.pos = route.s
      session.timer:step(sample)
      closeLap(session)
    elseif route.left and route.session then
      closeLapNow(route.session)
      route.session.timer:stop()
    end
  end
  -- a finished route stays on screen for a few seconds
  local shown = app.session
  local summary = shown.timer.summary
  if summary and summary ~= shown.lastSummary then shown.lastSummary, shown.summaryAt = summary, now end
  local best = network:pick(shown.route, options.route ~= '' and options.route or nil)
  if best and best ~= shown.route and (shown.route.on or now - (shown.summaryAt or -99) > SHOW_FINISHED_ROUTE) then
    show(routeSession(best))
    if best.on then say(best.name) end
  end
end

-- Moves to another timed stretch when the game turns out to start or stop its clock somewhere else
local function learnLayout(car)
  local changed, started = learner:step(car.splinePosition, car.speedKmh, car.lapTimeMs / 1000, car.lapCount)
  if changed then
    local old = app.session
    closeLapNow(old)
    openLayout(learner.start, learner.finish) -- also sets the laps of the old stretch aside
    local timer = app.session.timer
    if started then timer.pos = (timer.cfg.s0 > 0 and timer.cfg.s0 or 1) - 1e-6 -- right before the start line
    elseif timer:adopt(old.timer, sample.dt) then timer.onSector() end
  end
  if changed or learner.confirmed then
    learner.confirmed = nil
    app.session.store:write('layout', string.format('%.5f;%.5f;%d', learner.start, learner.finish, learner.sure and 1 or 0))
  end
end

function script.update(dt)
  if sim.isReplayActive or sim.isPaused or sim.isInMainMenu then return eachSession(closeLapNow) end
  if dt <= 0 or not app.hasLine then return end
  local car = ac.getCar(0)
  app.stillFor = (car.speedKmh < 3 or car.isInPitlane) and app.stillFor + dt or 0
  readCar(dt, car)
  if network then return updateNetwork(dt, car) end
  if car.splinePosition ~= car.splinePosition then return end -- not a number
  if layoutStore then
    if os.preciseClock() < layoutRetryAt then return end
    openTrack()
    if layoutStore then return end
  end
  if learner then learnLayout(car) end
  local session = app.session
  sample.pos, sample.gameClock = (car.splinePosition - session.cfg.off) % 1, car.lapTimeMs / 1000
  watchGameLaps(car, session.timer.clock)
  session.timer:step(sample)
  closeLap(session)
end

script.windowDelta, script.windowBrake, script.windowSectors, script.windowSettings = hud.windows(app)
