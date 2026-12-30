-- Files of one car on one track. Whatever cannot be written is kept and tried again with the next lap, and a file that exists
-- but cannot be read (open in another program, for example) is never replaced: it may hold laps that are nowhere else.
local M = {}

local LAP_FILES = { 'best', 'last', 'sectors', 'history' } -- the ones that only make sense for one timed stretch
local OLD_LAYOUT = '_old_layout'
local stores = {}

---@class Store
---@field dir string
---@field suffix string Added to the file names once the laps have been set aside.
---@field unsaved table<string, string> Contents still to be written, by file name.
---@field rows string[] Laps still to be added to the history.
---@field header string? First line of a new history file.
---@field unreadable table<string, boolean> Files that exist but could not be read.
---@field damaged table<string, boolean> Files with contents that make no sense. They are renamed before writing a new one.
---@field previous Store? Store of the earlier layout in the same folder, while its files could not be moved out of the way.
local Store = {}
Store.__index = Store

---@param dir string
---@param previous Store? Store of the earlier layout, if this one replaces it.
---@return Store
function M.open(dir, previous)
  local store = setmetatable({ dir = dir, suffix = '', unsaved = {}, rows = {}, unreadable = {}, damaged = {}, previous = previous }, Store)
  stores[#stores + 1] = store
  store:settle()
  return store
end

function Store:path(name, suffix) return self.dir .. '/' .. name .. (suffix or self.suffix) .. '.csv' end

---@param name string
---@return string? @nil when there is no such file or it cannot be read; see `unreadable`.
function Store:read(name)
  if self.previous then return nil end -- still the file of the other layout
  local text = io.load(self:path(name))
  self.unreadable[name] = not text and io.fileExists(self:path(name)) or nil
  return text
end

---Replaces a file, now or as soon as it is possible.
---@param name string
---@param text string
function Store:write(name, text)
  self.unsaved[name] = text
  self:flush()
end

---Adds a lap to the history, now or as soon as it is possible.
---@param header string First line, for a new file.
---@param row string
function Store:addLap(header, row)
  self.header, self.rows[#self.rows + 1] = header, row
  self:flush()
end

function Store:flushHistory()
  local text = io.load(self:path('history'))
  self.unreadable.history = not text and io.fileExists(self:path('history')) or nil
  if self.unreadable.history then return end
  text = (text or ''):gsub('%s+$', '') -- other programs leave an empty line at the end
  if text == '' then text = self.header end
  if io.save(self:path('history'), text .. '\n' .. table.concat(self.rows, '\n'), true) then self.rows = {} end
end

-- First ending that none of these files has yet: _name, _name_2, _name_3...
function Store:freeSuffix(names, ending)
  local suffix, n, taken = ending, 1, true
  while taken do
    taken = false
    for _, name in ipairs(names) do taken = taken or io.fileExists(self:path(name, suffix)) end
    if taken then n = n + 1; suffix = ending .. '_' .. n end
  end
  return suffix
end

-- Makes room for a new file where there is a damaged one. False while that is not possible
function Store:keepDamaged(name)
  if self.damaged[name] and io.fileExists(self:path(name)) then
    local kept = self:path(name, self:freeSuffix({ name }, self.suffix .. '_damaged'))
    if not io.move(self:path(name), kept, false) then return false end
  end
  self.damaged[name] = nil
  return true
end

---Tries to write everything that is still pending.
function Store:flush()
  if not next(self.unsaved) and #self.rows == 0 or not self:settle() then return end
  io.createDir(self.dir) -- it also returns false when the folder is already there, so only the result of io.save counts
  for name, text in pairs(self.unsaved) do
    if not self.unreadable[name] and self:keepDamaged(name) and io.save(self:path(name), text, true) then self.unsaved[name] = nil end
  end
  if #self.rows > 0 then self:flushHistory() end
end

---Laps saved over a different stretch cannot be compared: renames their files. Nothing is ever overwritten or deleted.
---@return boolean @False while some file could not be moved.
function Store:setAside()
  if not self:settle() then return false end
  if self.suffix == '' then
    self:flush()
    self.suffix = self:freeSuffix(LAP_FILES, OLD_LAYOUT) -- from now on, laps still pending go to the renamed files
    self.unsaved.layout, self.unreadable.layout = nil, nil -- the new layout has its own
  end
  for _, name in ipairs(LAP_FILES) do
    local from, to = self:path(name, ''), self:path(name)
    if io.fileExists(from) and not io.move(from, to, false) then return false end
    if self.unreadable[name] then self.unsaved[name], self.unreadable[name] = nil, nil end -- what is in the file comes first
  end
  self:flush()
  return true
end

-- Makes sure that the files of the earlier layout are out of the way
function Store:settle()
  if self.previous and self.previous:setAside() then self.previous = nil end
  return not self.previous
end

---Last chance to save, when the app is closed.
function M.flushAll() for _, store in ipairs(stores) do store:flush() end end

---@return string? @What to tell the driver, or nil when every file is fine.
function M.problem()
  for _, store in ipairs(stores) do
    if store.previous or next(store.unsaved) or #store.rows > 0 or next(store.unreadable) then
      return 'Some lap files could not be read or saved. Trying again.'
    end
  end
end

-- Folders of routes

local function hash(text)
  local h = 0
  for i = 1, #text do h = (h * 31 + text:byte(i)) % 4294967296 end
  return string.format('%04x%04x', math.floor(h / 65536), h % 65536)
end

---Folder name of a route. Only ASCII letters and digits are kept, so a name with characters beyond the Latin alphabet, or one
---that would end up in the folder of another route, also gets a number of its own.
---@param name string
---@param taken table<string, boolean> Folder names already in use; the new one is added.
---@return string
function M.routeFolder(name, taken)
  local folder = name:lower():gsub('[^%w]+', '_')
  local letters = name:gsub('\226\128[\128-\191]', '') -- dashes and quotes are not letters
  if letters:find('[\204-\255]') or taken[folder] then folder = folder .. '_' .. hash(name) end
  while taken[folder] do folder = folder .. '_' end
  taken[folder] = true
  return folder
end

return M
