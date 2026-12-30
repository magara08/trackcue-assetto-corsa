-- Minimal stand-in for the parts of the CSP Lua API used by the apps.
-- PY is a table filled in by harness.py before this file runs. Everything drawn is recorded as SVG and plain text.

-- Types
local function v2(x, y)
  return { x = x or 0, y = y or 0, set = function(s, a, b) s.x, s.y = a, b return s end }
end
vec2 = v2
rgbm = function(r, g, b, m) return { r = r, g = g, b = b, mult = m } end

-- Drawing
SHAPES, TEXTS, LABELS, PATH, FONT = {}, {}, {}, {}, 600
WINDOW_W, WINDOW_H = 420, 104
local function add(...) SHAPES[#SHAPES + 1] = string.format(...) end
local function css(c) return string.format('rgba(%.0f,%.0f,%.0f,%.3f)', c.r * 255, c.g * 255, c.b * 255, c.mult) end
local function label(l) LABELS[#LABELS + 1] = l end
local function cross(a, b, c) return (b.x - a.x) * (c.y - a.y) - (b.y - a.y) * (c.x - a.x) end
ui = {
  KeyIndex = { Insert = 45, Home = 36 },
  Alignment = { Start = 'start', Center = 'middle', End = 'end' },
  ComboFlags = { None = 0 },
  windowWidth = function() return WINDOW_W end,
  windowHeight = function() return WINDOW_H end,
  drawRectFilled = function(a, b, c, r)
    assert(a.x == a.x and b.x == b.x, 'NaN in a rectangle')
    local h = b.y - a.y
    add('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="%.1f" fill="%s"/>', a.x, a.y, math.max(0, b.x - a.x), h, math.min(r or 0, h / 2), css(c))
  end,
  drawTriangleFilled = function(a, b, c, col)
    assert(cross(a, b, c) > 0, 'the game does not draw triangles with this winding')
    add('<polygon points="%.1f,%.1f %.1f,%.1f %.1f,%.1f" fill="%s"/>', a.x, a.y, b.x, b.y, c.x, c.y, css(col))
  end,
  pathLineTo = function(p) PATH[#PATH + 1] = string.format('%.1f,%.1f', p.x, p.y) end,
  pathStroke = function(c, _, w)
    add('<polyline points="%s" fill="none" stroke="%s" stroke-width="%.1f" stroke-linejoin="round"/>', table.concat(PATH, ' '), css(c), w)
    PATH = {}
  end,
  pushDWriteFont = function(f) FONT = f:find('Weight=Bold') and 700 or 600 end,
  popDWriteFont = function() end,
  dwriteDrawTextClipped = function(s, size, a, b, al, _, _, c)
    assert(type(s) == 'string', 'text is ' .. type(s))
    TEXTS[#TEXTS + 1] = s
    local x = al == 'start' and a.x or al == 'end' and b.x or (a.x + b.x) / 2
    add('<text x="%.1f" y="%.1f" font-size="%.1f" font-weight="%d" text-anchor="%s" fill="%s">%s</text>', x, (a.y + b.y) / 2 + size * 0.27, size * 0.8, FONT, al, css(c), s)
  end,
  checkbox = function(l) label(l) return CLICK == l end,
  slider = function(_, v) return v end,
  setNextItemWidth = function() end,
  offsetCursorY = function() end,
  sameLine = function() end,
  text = label,
  textWrapped = label,
  combo = function(_, _, _, f) f() end,
  selectable = function(l) label(l) return CLICK == l end,
}
function begin(w, h) SHAPES, TEXTS, LABELS, PATH, WINDOW_W, WINDOW_H = {}, {}, {}, {}, w, h end

-- Game state
NOW, STORE, BUTTONS = 0, {}, {}
os.preciseClock = function() return NOW end
script = {}
sim = { trackLengthM = 0, isPaused = false, isReplayActive = false, isInMainMenu = false, isOnlineRace = false }
car = {
  position = { x = 0, y = 0, z = 0 }, look = { x = 0, y = 0, z = 1 }, acceleration = { x = 0, y = 0, z = 0 },
  speedKmh = 0, gas = 0, brake = 0, gear = 1, steer = 0, wheelsOutside = 0,
  splinePosition = 0, lapTimeMs = 0, previousLapTimeMs = 0, lapCount = 0, lapCutsCount = 0, lastLapCutsCount = 0,
  isLapValid = true, isLastLapValid = true, isInPitlane = false, isAIControlled = false, isUserControlled = true, resetCounter = 0,
}

-- Events: fire(name, ...) calls every callback registered for it
local listeners = {}
local function on(name, f) listeners[name] = listeners[name] or {}; table.insert(listeners[name], f) return function() end end
function fire(name, ...) for _, f in ipairs(listeners[name] or {}) do f(...) end end

ac = {
  FolderID = { Cfg = 'cfg', ACDocuments = 'documents' },
  getFolder = function(id) return id == 'cfg' and PY.docs .. '/cfg' or PY.docs end,
  getSim = function() return sim end,
  getCar = function(i) return (i or 0) == 0 and car or nil end,
  getCarID = function() return PY.car end,
  getTrackID = function() return PY.track end,
  getTrackLayout = function() return PY.layout end,
  getTrackFullID = function(sep) return PY.track .. (PY.layout ~= '' and sep .. PY.layout or '') end,
  getTrackSectorName = function(s) return PY.sector_name(s) end,
  hasTrackSpline = function() return PY.spline end,
  trackProgressToWorldCoordinate = function(s) local x, z = PY.at(s) return { x = x, y = 0, z = z } end,
  storage = function(t) return t end,
  store = function(k, v) STORE[k] = v end,
  load = function(k) return STORE[k] end,
  ControlButton = function(id) return { onPressed = function(_, f) BUTTONS[id] = f end, control = function() end } end,
  saveCarStateAsync = function(f) f(PY.save_error or nil, not PY.save_error and 'state' or nil) end,
  loadCarState = function() return PY.can_load end,
  onSessionStart = function(f) return on('sessionStart', f) end,
  onCarJumped = function(_, f) return on('carJumped', f) end,
  onLapCompleted = function(_, f) return on('lapCompleted', f) end,
  onRelease = function(f) return on('release', f) end,
  getPatchVersionCode = function() return 3465 end,
  log = function() end,
}

-- Files
io.load = function(f, fallback) local s = PY.load(f) if s == nil then return fallback end return s end
io.save = function(f, d, ensure) return PY.save(f, d, ensure) end
io.fileExists = function(f) return PY.exists(f) end
io.createDir = function(d) return PY.mkdir(d) end
io.deleteFile = function(f) return PY.delete(f) end
io.move = function(a, b, replace) return PY.move(a, b, replace or false) end
