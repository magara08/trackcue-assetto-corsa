-- Everything TrackCue Delta draws. Reads the state of the app and changes nothing but the options.
-- Windows are laid out in fixed units (420 x 104 for the main one) and scaled to whatever size the user gives them.
local storage = require('storage')
local M = {}

local SHOW_LAP, SHOW_SECTOR, SHOW_MESSAGE = 5, 3, 2.5 -- seconds that each result stays on screen
local FULL_BAR = 2 -- seconds of delta that fill half of the bar
local CUE_TIME, CUE_MIN_METRES, CUE_MIN_SPEED = 3, 60, 40 -- the braking cue starts this many seconds, or metres, before the point
local STILL_FOR = 1 -- seconds standing still until the sector table appears

local WHITE, GREY, DIM = rgbm(1, 1, 1, 1), rgbm(0.74, 0.78, 0.82, 1), rgbm(0.56, 0.6, 0.65, 1)
local GREEN, RED, VIOLET, AMBER = rgbm(0.32, 0.88, 0.48, 1), rgbm(1, 0.4, 0.36, 1), rgbm(0.8, 0.55, 1, 1), rgbm(1, 0.72, 0.2, 1)
local BACKGROUND, LINE, TRACK = rgbm(0.04, 0.05, 0.06, 0.7), rgbm(1, 1, 1, 0.12), rgbm(1, 1, 1, 0.1)
local LEFT, CENTER, RIGHT = ui.Alignment.Start, ui.Alignment.Center, ui.Alignment.End
local BOLD, SEMIBOLD = 'Segoe UI;Weight=Bold', 'Segoe UI;Weight=SemiBold'

-- Basic shapes. The two points are reused to avoid creating garbage every frame
local scale, p1, p2 = 1, vec2(), vec2()
local function fitWindow(w, h) scale = math.min(ui.windowWidth() / w, ui.windowHeight() / h) end
local function box(x, y, w, h, color, radius)
  ui.drawRectFilled(p1:set(x * scale, y * scale), p2:set((x + w) * scale, (y + h) * scale), color, (radius or 0) * scale)
end
local function text(s, size, x, y, w, h, align, color)
  ui.dwriteDrawTextClipped(s, size * scale, p1:set(x * scale, y * scale), p2:set((x + w) * scale, (y + h) * scale), align, CENTER, false, color or WHITE)
end

-- Numbers

---@param t number? Seconds.
---@param decimals integer 1 or 3
local function lapTime(t, decimals)
  if not t then return decimals == 1 and '-:--.-' or '-:--.---' end
  local unit = 10 ^ decimals
  t = math.floor(t * unit + 0.5) / unit -- round first, so 59.97 never reads 0:60.0
  local minutes = math.floor(t / 60)
  return string.format(decimals == 1 and '%d:%04.1f' or '%d:%06.3f', minutes, t - minutes * 60)
end
local function sectorTime(t) return not t and '-' or t >= 59.95 and lapTime(t, 1) or string.format('%.1f', t) end
local function signed(delta) return math.abs(delta) < 0.005 and '0.00' or string.format('%+.2f', delta) end
local function deltaColor(delta) return not delta and DIM or delta < -0.005 and GREEN or delta > 0.005 and RED or GREY end

---@param app AppState
---@return function, function, function, function @Delta, brake cue, sectors and settings windows.
function M.windows(app)
  local options, sim = app.options, ac.getSim()
  local held = { sector = nil, delta = nil } -- delta at the end of the last sector, for when it is not shown live

  local function background(w, h)
    BACKGROUND.mult = options.alpha
    if options.alpha > 0 then box(0, 0, w, h, BACKGROUND, 8) end
  end

  local function deltaWindow()
    if sim.isReplayActive then return end
    fitWindow(420, 104)
    local timer = app.session.timer
    background(420, options.records and 104 or 78)
    local summary = timer.summary
    local finished = summary and (not timer.running or timer.clock - summary.at < SHOW_LAP)
    local running = timer.running and not finished
    local outLap = running and timer.partial and not timer.repeating and not app.network -- on the way to the start line
    local delta
    if finished then delta = summary.delta
    elseif running and not outLap then
      if options.live then delta = timer.delta
      else
        if timer.closedSector ~= held.sector then held.sector, held.delta = timer.closedSector, timer.delta end
        if (timer.sectorIndex or 1) > 1 then delta = held.delta end
      end
    end
    local timed, reference = running and not timer.partial, timer:reference()
    local color = finished and summary.record and VIOLET or deltaColor(delta)

    ui.pushDWriteFont(BOLD)
    text(finished and lapTime(summary.time, 3) or lapTime(timed and timer.time or nil, 1), 27, 14, 4, 126, 36, LEFT)
    text(delta and signed(delta) or '--', 42, 135, 2, 150, 48, CENTER, color)
    if not finished then text(lapTime(timed and delta and reference and reference.time + delta or nil, 1), 27, 280, 4, 126, 36, RIGHT) end
    ui.popDWriteFont()
    ui.pushDWriteFont(SEMIBOLD)
    text(finished and 'LAST LAP' or outLap and 'OUT LAP' or 'LAP', 12, 14, 38, 100, 16, LEFT, DIM)
    if not finished then text('PREDICTED', 12, 306, 38, 100, 16, RIGHT, DIM) end

    -- bar: left and green when ahead, right and red when behind
    box(14, 60, 392, 8, TRACK, 4)
    if delta then
      local w = math.min(1, math.abs(delta) / FULL_BAR) * 196
      box(delta > 0 and 210 or 210 - w, 60, w, 8, color, 4)
    end
    box(209, 57, 2, 14, WHITE)

    -- bottom line: records, replaced for a moment by a message or by the sector just closed
    local sector = timer.closedSector
    if os.preciseClock() - app.messageAt < SHOW_MESSAGE then text(app.message, 15, 14, 76, 392, 22, CENTER, GREY)
    elseif options.flash and running and not outLap and sector and timer.clock - sector.at < SHOW_SECTOR then
      text(app.session.cfg.sectors[sector.index][1], 16, 14, 76, 230, 22, LEFT)
      text(sector.delta and signed(sector.delta) or sectorTime(sector.time), 18, 256, 76, 150, 22, RIGHT,
        sector.offTrack and DIM or sector.record and VIOLET or deltaColor(sector.delta))
    elseif not app.hasLine then text('NO TRACK LINE', 13, 14, 76, 392, 22, CENTER, DIM)
    elseif options.records then
      text('BEST', 12, 14, 76, 40, 22, LEFT, DIM); text(lapTime(timer.best and timer.best.time, 3), 15, 52, 76, 110, 22, LEFT, GREY)
      text('IDEAL', 12, 256, 76, 60, 22, RIGHT, DIM); text(lapTime(timer:ideal(), 3), 15, 306, 76, 100, 22, RIGHT, GREY)
    end
    ui.popDWriteFont()
  end

  -- Braking cue: fills up towards the braking point of your best lap, turns red on it and goes away once you brake
  local function brakeWindow()
    if sim.isReplayActive then return end
    fitWindow(420, 22)
    local timer, sample = app.session.timer, app.sample
    if not timer.running or sample.brake > 0.05 or sample.speed < CUE_MIN_SPEED then return end
    local metres, late = timer:nextBrake(timer.pos, sample.speed)
    local reach = math.max(CUE_MIN_METRES, sample.speed / 3.6 * CUE_TIME)
    if not metres or metres >= reach or metres <= 0 and not late then return end
    local fill = late and 1 or 1 - metres / reach
    background(420, 22)
    box(5, 5, 410, 12, TRACK, 5)
    box(5, 5, 410 * math.max(0.03, fill), 12, late and RED or fill > 0.6 and AMBER or GREY, 5)
  end

  -- Sector table: only while standing still or in the pits, unless set to stay
  local function sectorsWindow()
    if sim.isReplayActive then return end
    local timer, sectors = app.session.timer, app.session.cfg.sectors
    local count = #sectors
    local height = 66 + count * 22
    fitWindow(300, height)
    if app.stillFor < STILL_FOR and not options.table then return end
    background(300, height)
    ui.pushDWriteFont(SEMIBOLD)
    text(app.network and app.session.route.name:upper() or 'SECTOR', 12, 14, 6, 150, 22, LEFT, DIM)
    text('LAST', 12, 160, 6, 60, 22, RIGHT, DIM); text('BEST', 12, 226, 6, 60, 22, RIGHT, DIM)
    box(12, 29, 276, 1, LINE)
    for i = 1, count do
      local y, result, last, best = 10 + i * 22, timer.sectorResults[i], timer.lastSectors[i], timer.bestSectors[i]
      local color = GREY
      if result and result.offTrack then color = DIM
      elseif last and best and last <= best + 0.0005 then color = VIOLET
      elseif last and best and last - best > 0.05 then color = RED end
      text(sectors[i][1], 15, 14, y, 150, 22, LEFT)
      text(sectorTime(last), 15, 160, y, 60, 22, RIGHT, color)
      text(sectorTime(best), 15, 226, y, 60, 22, RIGHT, GREY)
    end
    local y = 34 + count * 22
    box(12, y, 276, 1, LINE)
    text('IDEAL LAP', 12, 14, y + 4, 120, 22, LEFT, DIM); text(lapTime(timer:ideal(), 3), 16, 140, y + 4, 146, 22, RIGHT, VIOLET)
    ui.popDWriteFont()
  end

  local function toggle(label, key)
    if ui.checkbox(label, options[key]) then options[key] = not options[key] end
  end

  -- The only place that mentions problems: nothing to read while driving
  local function settingsWindow()
    toggle('Live delta (off: only at the end of each sector)', 'live')
    toggle('Best and ideal lap', 'records')
    toggle('Show each sector result for 3 seconds', 'flash')
    toggle('Keep the sector table visible while driving', 'table')
    ui.setNextItemWidth(200)
    options.alpha = ui.slider('##alpha', options.alpha, 0, 1, 'Background: %.2f')
    if app.network then
      ui.offsetCursorY(8)
      ui.text('Route')
      ui.setNextItemWidth(300)
      ui.combo('##route', options.route == '' and 'Detect automatically' or options.route, ui.ComboFlags.None, function()
        if ui.selectable('Detect automatically', options.route == '') then options.route = '' end
        for _, route in ipairs(app.network.routes) do
          if ui.selectable(string.format('%s  (%.1f km)', route.name, (route.to - route.from) / 1000), options.route == route.name) then options.route = route.name end
        end
      end)
    end
    ui.offsetCursorY(8)
    ui.text('Repeat a section (practice, no opponents)')
    ui.text('Save point'); ui.sameLine(130); app.saveButton:control(vec2(180, 0))
    ui.text('Return to point'); ui.sameLine(130); app.returnButton:control(vec2(180, 0))
    ui.offsetCursorY(8)
    ui.textWrapped('Laps are saved in Documents/Assetto Corsa/TrackCueDelta. history.csv has the times of every lap.')
    local problem = storage.problem() or app.routeFileProblem and 'The route file of this track cannot be used.'
    if problem then ui.textWrapped(problem) end
  end

  return deltaWindow, brakeWindow, sectorsWindow, settingsWindow
end

return M
