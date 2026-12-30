-- The game runs the apps in LuaJIT and adds its own API to it
std = "luajit"
max_line_length = false

globals = { "script" } -- the apps add their callbacks to it
read_globals = {
  "ac", "ui", "vec2", "rgbm",
  io = { fields = { "createDir", "fileExists", "load", "move", "save" } },
  os = { fields = { "preciseClock" } },
}
