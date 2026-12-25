local M = {}

-- Neovim config name -> Mason package name.
M.servers = {
	astro = "astro-language-server",
	basedpyright = "basedpyright",
	clangd = "clangd",
	cssls = "css-lsp",
	elixirls = "elixir-ls",
	eslint = "eslint-lsp",
	gopls = "gopls",
	html = "html-lsp",
	lua_ls = "lua-language-server",
	rust_analyzer = "rust-analyzer",
	ts_ls = "typescript-language-server",
	vimls = "vim-language-server",
}

M.parsers = { "c", "go", "javascript", "lua", "python", "typescript" }

function M.install()
	local registry = require("mason-registry")
	local missing = vim.tbl_filter(function(package)
		return not registry.is_installed(package)
	end, vim.tbl_values(M.servers))
	if #missing > 0 then
		table.sort(missing)
		vim.cmd.MasonInstall({ args = missing })
	end

	local ok = require("nvim-treesitter").install(M.parsers):wait(300000)
	assert(ok, "Failed to install one or more Tree-sitter parsers")
end

return M
