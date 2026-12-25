local meh = { "ctrl", "alt", "shift" }
local keysByApp = {
	["Docker Desktop"] = "d",
	["Finder"] = "f",
	["Rex"] = "t",
	["Google Chrome"] = "b",
	["Zoom.US"] = "z",
	["Obsidian"] = "g",
	["Intellij IDEA"] = "p",
	["Calendar"] = "c",
	["DaVinci Resolve"] = "v",
}

for app, key in pairs(keysByApp) do
	hs.hotkey.bind(meh, key, function()
		hs.application.launchOrFocus(app)
	end)
end

hs.hotkey.bind(meh, "r", hs.reload)
