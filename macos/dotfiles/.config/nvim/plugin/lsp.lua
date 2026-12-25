-- TODO: migrate to built-in LSP features
vim.pack.add({
	"https://www.github.com/williamboman/mason.nvim",
	"https://www.github.com/williamboman/mason-lspconfig.nvim",
	"https://www.github.com/neovim/nvim-lspconfig",
	"https://www.github.com/JetBrains/intellij-lsp.nvim",
})

local tools = require("language_tools")

local settings = {
	clangd = {
		cmd = { "clangd", "--log=verbose" },
		filetypes = { "c", "cpp", "h" },
	},
	elixirls = {
		flags = {
			debounce_text_changes = 150,
		},
		elixirLS = {
			dialyzerEnabled = false,
			fetchDeps = false,
		},
	},
	lua_ls = {
		settings = {
			Lua = {
				diagnostics = {
					globals = {
						"vim",
					},
				},
			},
		},
	},
	basedpyright = {
		root_markers = {
			"pyrightconfig.json",
			"pyproject.toml",
		},
		settings = {
			pyright = {
				disableOrganizeImports = true,
			},
			python = {
				analysis = {
					ignore = { "*" },
				},
			},
		},
	},
	rust_analyzer = {
		rust_analyzer = {
			cargo = {
				features = "all",
			},
		},
	},
}

require("mason").setup()

local servers = vim.tbl_keys(tools.servers)
local capabilities = require("cmp_nvim_lsp").default_capabilities()
for _, server in ipairs(servers) do
	vim.lsp.config(server, vim.tbl_extend("force", { capabilities = capabilities }, settings[server] or {}))
end

require("mason-lspconfig").setup({ automatic_enable = servers })

require("intellij-lsp").setup({
	completion = false,
	references = false,
	keymaps = false,
	single_key_select = false,
	inlay_hints = false,
	signature_help = false,
})

vim.o.winborder = "single"
vim.keymap.set("n", "K", function()
	vim.lsp.buf.hover({ border = "rounded" })
end)
