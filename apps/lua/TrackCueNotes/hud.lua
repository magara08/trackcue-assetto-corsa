-- Draws the pace note. Decides nothing: what to show arrives in a Note.
local M = {}
local floor, max, min, sin, cos, rad = math.floor, math.max, math.min, math.sin, math.cos, math.rad

---What to show now. Without `corner` and `fork` the window stays empty.
---@class Note
---@field corner Corner?
---@field linked Corner? Corner right after it.
---@field fork boolean? A fork of the route, shown instead of a corner.
---@field side integer? Side to take at the fork: 1 right, -1 left.
---@field distance number? Metres to the corner or the fork; 0 or less once inside the corner.

-- The design is this big and scales with the window
local WIDTH, HEIGHT = 220, 100
local WHITE, FADED, FORK_COLOR = rgbm(1, 1, 1, 1), rgbm(1, 1, 1, 0.25), rgbm(0.45, 0.72, 1, 1)
local BACKGROUND = rgbm(0.04, 0.05, 0.06, 0.7)
-- By severity, from 1 (slowest, red) to 6 (fastest, green)
local SEVERITY_COLORS = {
  rgbm(1, 0.3, 0.27, 1), rgbm(1, 0.5, 0.2, 1), rgbm(1, 0.72, 0.2, 1),
  rgbm(0.95, 0.9, 0.3, 1), rgbm(0.65, 0.9, 0.35, 1), rgbm(0.32, 0.88, 0.48, 1),
}
local CENTER = ui.Alignment.Center

local scale, p1, p2, p3 = 1, vec2(), vec2(), vec2() -- points reused in every call, to leave no garbage behind
local function text(s, size, x, y, w, h, color)
  ui.dwriteDrawTextClipped(s, size * scale, p1:set(x * scale, y * scale), p2:set((x + w) * scale, (y + h) * scale), CENTER, CENTER, false, color)
end

-- Arrows. Shapes are defined for a turn to the right, in units of their own that arrow() fits into a box: x to the right, y down
local HEAD, LINE = 0.26, 0.17 -- half the width of the head and thickness of the line

-- Completes a line of points with the head at its end, pointing towards dx, dy, and the size of the whole
local function withHead(points, dx, dy)
  local last = points[#points]
  local s = {
    points = points,
    tipX = last[1] + dx * HEAD * 1.1, tipY = last[2] + dy * HEAD * 1.1,
    rightX = last[1] - dy * HEAD, rightY = last[2] + dx * HEAD,
    leftX = last[1] + dy * HEAD, leftY = last[2] - dx * HEAD,
  }
  local x0, x1 = min(s.tipX, s.rightX, s.leftX), max(s.tipX, s.rightX, s.leftX)
  local y0, y1 = min(s.tipY, s.rightY, s.leftY), max(s.tipY, s.rightY, s.leftY)
  for _, p in ipairs(points) do x0, x1, y0, y1 = min(x0, p[1]), max(x1, p[1]), min(y0, p[2]), max(y1, p[2]) end
  s.centerX, s.centerY, s.size = (x0 + x1) / 2, (y0 + y1) / 2, max(x1 - x0 + LINE, y1 - y0 + LINE)
  return s
end

local FORK_ARROW = withHead({ { 0, 0 }, { 0, -0.45 }, { 0.42, -0.95 } }, 0.64, -0.77)

-- Arrow that bends as much as the corner does, in steps of 15 degrees
local cornerArrows = {}
local function cornerArrow(angle)
  local degrees = max(30, min(180, floor(angle / 15 + 0.5) * 15))
  if cornerArrows[degrees] then return cornerArrows[degrees] end
  -- hairpins bend tighter, or they would look too small in the box
  local turn, radius, tail = rad(degrees), degrees > 135 and 0.3 or 0.42, degrees > 135 and 0.25 or 0.3
  local points = { { 0, 0 }, { 0, -0.5 } }
  for i = 1, 14 do
    local a = turn * i / 14
    points[#points + 1] = { radius - radius * cos(a), -0.5 - radius * sin(a) }
  end
  local last = points[#points]
  points[#points + 1] = { last[1] + sin(turn) * tail, last[2] - cos(turn) * tail }
  cornerArrows[degrees] = withHead(points, sin(turn), -cos(turn))
  return cornerArrows[degrees]
end

-- side: 1 as defined, -1 mirrored
local function arrow(s, side, x, y, size, color)
  local fit = size / s.size
  local function place(v, px, py)
    return v:set((x + size / 2 + (px - s.centerX) * fit * side) * scale, (y + size / 2 + (py - s.centerY) * fit) * scale)
  end
  for _, p in ipairs(s.points) do ui.pathLineTo(place(p1, p[1], p[2])) end
  ui.pathStroke(color, false, LINE * fit * scale)
  -- the game only draws triangles whose corners go clockwise on screen; mirroring turns them around, so two of them swap places
  if side > 0 then ui.drawTriangleFilled(place(p1, s.tipX, s.tipY), place(p2, s.rightX, s.rightY), place(p3, s.leftX, s.leftY), color)
  else ui.drawTriangleFilled(place(p1, s.tipX, s.tipY), place(p2, s.leftX, s.leftY), place(p3, s.rightX, s.rightY), color) end
end

-- In steps of 5 m up to 100 m and of 10 m from there on. Nothing once inside the corner
local function metres(distance)
  if distance <= 0 then return '' end
  local step = distance > 100 and 10 or 5
  return string.format('%d m', max(5, floor(distance / step + 0.5) * step))
end

local function drawFork(note)
  local side = note.side
  -- the road not taken, faded, then the way to go
  ui.pathLineTo(p1:set(50 * scale, 56 * scale))
  ui.pathLineTo(p1:set((50 - side * 26) * scale, 18 * scale))
  ui.pathStroke(FADED, false, 9 * scale)
  arrow(FORK_ARROW, side, side > 0 and 34 or 6, 14, 60, FORK_COLOR)
  text(metres(note.distance), 28, 96, 20, 114, 60, WHITE)
end

local function drawCorner(note)
  local corner, linked = note.corner, note.linked
  local color = SEVERITY_COLORS[corner.severity]
  arrow(cornerArrow(corner.angle), corner.side, 12, 12, 76, color)
  text(tostring(corner.severity), 50, 96, 4, 50, 58, color)
  text(metres(note.distance), 20, 90, 64, 80, 28, WHITE)
  if linked then
    color = SEVERITY_COLORS[linked.severity]
    arrow(cornerArrow(linked.angle), linked.side, 166, 14, 36, color)
    text(tostring(linked.severity), 24, 164, 60, 40, 30, color)
  end
end

---Draws the window. Without anything to show it leaves it empty.
---@param note Note
---@param opacity number Of the background, 0 to 1.
function M.draw(note, opacity)
  if not note.corner and not note.fork then return end
  scale = min(ui.windowWidth() / WIDTH, ui.windowHeight() / HEIGHT)
  if opacity > 0 then
    BACKGROUND.mult = opacity
    ui.drawRectFilled(p1:set(0, 0), p2:set(WIDTH * scale, HEIGHT * scale), BACKGROUND, 8 * scale)
  end
  ui.pushDWriteFont('Segoe UI;Weight=Bold')
  if note.fork then drawFork(note) else drawCorner(note) end
  ui.popDWriteFont()
end

return M
