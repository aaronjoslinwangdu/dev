local M = {}

function M.merge(t1, t2)
	local merged = {}
	for k, v in pairs(t1) do
		merged[k] = v
	end
	if t2 ~= nil then
		for k, v in pairs(t2) do
			merged[k] = v
		end
	end
	return merged
end

function M.keys(t)
	local keys = {}
	for k, _ in pairs(t) do
		table.insert(keys, k)
	end
	return keys
end

function M.values(t)
	local values = {}
	for _, v in pairs(t) do
		table.insert(values, v)
	end
	return values
end

function M.map(t, fn)
	local mapped = {}
	for _, v in pairs(t) do
		table.insert(mapped, fn(v))
	end
	return mapped
end

function M.split(s, delimiter)
	local result = {}
	for match in (s .. delimiter):gmatch("(.-)" .. delimiter) do
		table.insert(result, match)
	end
	return result
end

local function github_repo(remote)
	local host, path = remote:match("^https://([^/]+)/([^?#]+)$")
	if host then
		if host ~= "github.com" and host ~= "www.github.com" then
			return nil
		end
	else
		path = remote:match("^git@github%.com:(.+)$") or remote:match("^ssh://git@github%.com/(.+)$")
	end
	if not path then
		return nil
	end
	path = path:gsub("/+$", ""):gsub("%.git$", "")
	return path:match("^[%w_.-]+/[%w_.-]+$")
end

function M.open_selected_region_in_github()
	local function warn(message)
		vim.notify(message, vim.log.levels.WARN)
	end

	local file = vim.api.nvim_buf_get_name(0)
	if file == "" or vim.bo.buftype ~= "" then
		return warn("Not a file buffer")
	end
	if vim.fn.executable("git") ~= 1 then
		return warn("Git is not available")
	end
	local dir = vim.fs.dirname(file)
	-- Resolve symlinked directories, but preserve the filename (which Git may track as a symlink).
	dir = vim.uv.fs_realpath(dir) or dir
	local function git(...)
		local result = vim.system({ "git", "-C", dir, ... }, { text = true }):wait(3000)
		if result.code == 0 then
			return (result.stdout:gsub("\n$", ""))
		end
	end

	local root = git("rev-parse", "--show-toplevel")
	local path = root and vim.fs.relpath(root, vim.fs.joinpath(dir, vim.fs.basename(file)))
	if not path then
		return warn("This file is not in a Git worktree")
	end
	local remote = git("remote", "get-url", "origin")
	local repo = remote and github_repo(remote)
	if not repo then
		return warn("This repo has no GitHub origin")
	end
	local sha = git("rev-parse", "--verify", "HEAD")
	if not sha then
		return warn("This repo has no commit at HEAD")
	end
	local committed = git("show", sha .. ":" .. path)
	if committed == nil then
		return warn("This file does not exist in HEAD; commit it before opening it on GitHub")
	end

	local encoded = table.concat(vim.tbl_map(function(part)
		return vim.uri_encode(part, "rfc3986")
	end, vim.split(path, "/", { plain = true })), "/")
	local url = "https://github.com/" .. repo .. "/blob/" .. sha .. "/" .. encoded
	local buffer = table.concat(vim.api.nvim_buf_get_lines(0, 0, -1, false), "\n")
	if buffer == committed then
		local line = vim.fn.line(".")
		local mode = vim.fn.mode()
		local visual = mode == "v" or mode == "V" or mode == "\22"
		local anchor = visual and vim.fn.line("v") or line
		local first, last = math.min(line, anchor), math.max(line, anchor)
		url = url .. "#L" .. first .. (first ~= last and "-L" .. last or "")
	else
		warn("Buffer differs from HEAD; opening the committed file without line numbers")
	end
	vim.ui.open(url)
end

function M.yank_path()
	local filepath = vim.fn.expand("%:~")
	vim.fn.setreg("+", filepath)
end

function M.insert_lines(is_above)
	local repeated = vim.fn["repeat"]({ "" }, vim.v.count1)
	local line = vim.api.nvim_win_get_cursor(0)[1]
	vim.api.nvim_buf_set_lines(0, line - is_above, line - is_above, true, repeated)
end

return M
